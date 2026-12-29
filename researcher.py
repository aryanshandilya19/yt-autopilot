import datetime as dt
import os
import random
import time
import xml.etree.ElementTree as ET
import requests
from llm_router import ask_json

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; DeepSignalBot/3.0)"}


def fetch_hacker_news(limit: int = 12) -> list[dict]:
    items = []
    try:
        ids = requests.get(
            "https://hacker-news.firebaseio.com/v0/topstories.json", timeout=12
        ).json()[:limit]
        for story_id in ids:
            s = requests.get(
                f"https://hacker-news.firebaseio.com/v0/item/{story_id}.json", timeout=8
            ).json()
            if s and s.get("title"):
                items.append({
                    "source": "hacker_news",
                    "license": "public_metadata",
                    "title": s["title"],
                    "metric": f"{s.get('score', 0)} pts",
                    "url": s.get("url") or f"https://news.ycombinator.com/item?id={story_id}",
                })
    except Exception as e:
        print(f"[RESEARCH] Hacker News skipped: {e}")
    return items


def _reconstruct_abstract(inv_idx: dict | None, max_words: int = 70) -> str:
    if not inv_idx or not isinstance(inv_idx, dict):
        return ""
    pairs = sorted((pos, word) for word, positions in inv_idx.items() for pos in positions)
    return " ".join(w for _, w in pairs[:max_words])


def fetch_openalex_cc0(topics: list[str], limit: int = 6) -> list[dict]:
    """OpenAlex metadata is CC0 (permits commercial reuse). Uses rolling 180-day window."""
    if not topics:
        return []
    items = []
    topic = random.choice(topics)
    start_date = (dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=180)).isoformat()
    params = {
        "search": topic,
        "filter": f"from_publication_date:{start_date},is_oa:true",
        "sort": "cited_by_count:desc",
        "per_page": limit,
        "select": "title,publication_date,cited_by_count,doi,abstract_inverted_index,primary_location",
    }
    api_key = os.getenv("OPENALEX_API_KEY", "").strip()
    if api_key:
        params["api_key"] = api_key
    try:
        r = requests.get("https://api.openalex.org/works", params=params, headers=HEADERS, timeout=15)
        r.raise_for_status()
        for w in r.json().get("results", []):
            title = (w.get("title") or "").strip()
            if not title:
                continue
            src_url = w.get("doi") or (w.get("primary_location") or {}).get("landing_page_url") or ""
            items.append({
                "source": "openalex_cc0",
                "license": "CC0",
                "title": title,
                "summary": _reconstruct_abstract(w.get("abstract_inverted_index")),
                "metric": f"{w.get('cited_by_count', 0)} citations",
                "url": src_url,
            })
    except Exception as e:
        print(f"[RESEARCH] OpenAlex skipped: {e}")
    return items


def fetch_arxiv_metadata(categories: list[str], limit: int = 6) -> list[dict]:
    """Respects arXiv API etiquette: metadata + abstract link only, 1 request per 3s."""
    if not categories:
        return []
    cat = random.choice(categories)
    items = []
    try:
        time.sleep(3.1)
        r = requests.get(
            "https://export.arxiv.org/api/query",
            params={
                "search_query": f"cat:{cat}",
                "sortBy": "submittedDate",
                "sortOrder": "descending",
                "max_results": limit,
            },
            headers=HEADERS,
            timeout=18,
        )
        r.raise_for_status()
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        root = ET.fromstring(r.content)
        for entry in root.findall("atom:entry", ns):
            title = " ".join((entry.findtext("atom:title", "", ns) or "").split())
            summary = " ".join((entry.findtext("atom:summary", "", ns) or "").split())[:350]
            link = (entry.findtext("atom:id", "", ns) or "").strip()
            if title:
                items.append({
                    "source": f"arxiv_{cat}",
                    "license": "metadata_only_cite_url",
                    "title": title,
                    "summary": summary,
                    "metric": "recent preprint",
                    "url": link,
                })
    except Exception as e:
        print(f"[RESEARCH] arXiv skipped: {e}")
    return items


def fetch_nasa_donki_space_weather() -> list[dict]:
    """Active NASA CCMC DONKI API (legacy APOD retired Dec 1, 2026; api.nasa.gov/DONKI/FLR returns 404)."""
    items = []
    end_d = dt.datetime.now(dt.timezone.utc).date()
    start_d = end_d - dt.timedelta(days=14)
    try:
        r = requests.get(
            "https://ccmc.gsfc.nasa.gov/DONKI-API/get/FLR",
            params={"startDate": str(start_d), "endDate": str(end_d)},
            headers=HEADERS,
            timeout=12,
        )
        r.raise_for_status()
        payload = r.json()
        flares = payload if isinstance(payload, list) else []
        for f in flares[:3]:
            items.append({
                "source": "nasa_donki_public_domain",
                "license": "US_Gov_Public_Domain",
                "title": f"Solar Flare Class {f.get('classType', 'Unknown')} ({f.get('peakTime', '')[:10]})",
                "summary": f"Detected by NASA DONKI; active region {f.get('activeRegionNum')}",
                "metric": f.get("classType", "event"),
                "url": f.get("link", "https://ccmc.gsfc.nasa.gov/DONKI/"),
            })
    except Exception as e:
        print(f"[RESEARCH] NASA DONKI skipped: {e}")
    return items


def fetch_youtube_velocity(api_key: str, queries: list[str]) -> list[dict]:
    """Topic trend signal ONLY; does not download or reuse third-party videos."""
    if not api_key or not queries:
        return []
    items = []
    query = random.choice(queries)
    published_after = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        sr = requests.get(
            "https://www.googleapis.com/youtube/v3/search",
            params={
                "part": "snippet",
                "q": query,
                "type": "video",
                "order": "viewCount",
                "publishedAfter": published_after,
                "maxResults": 8,
                "key": api_key,
            },
            timeout=15,
        )
        sr.raise_for_status()
        vid_ids = [it["id"]["videoId"] for it in sr.json().get("items", []) if it.get("id", {}).get("videoId")]
        if not vid_ids:
            return []
        vr = requests.get(
            "https://www.googleapis.com/youtube/v3/videos",
            params={"part": "snippet,statistics", "id": ",".join(vid_ids), "key": api_key},
            timeout=15,
        )
        vr.raise_for_status()
        now = dt.datetime.now(dt.timezone.utc)
        scored = []
        for v in vr.json().get("items", []):
            title = v["snippet"]["title"]
            views = int(v.get("statistics", {}).get("viewCount", 0))
            pub = dt.datetime.fromisoformat(v["snippet"]["publishedAt"].replace("Z", "+00:00"))
            age_hrs = max((now - pub).total_seconds() / 3600.0, 1.0)
            scored.append((round(views / age_hrs, 1), title, views))
        scored.sort(reverse=True)
        for vel, title, views in scored[:5]:
            items.append({
                "source": "youtube_trend_signal",
                "license": "topic_inspiration_only",
                "title": title,
                "metric": f"{views} views (~{vel}/hr)",
                "url": "",
            })
    except Exception as e:
        print(f"[RESEARCH] YouTube velocity skipped: {e}")
    return items


def fetch_google_trends_optional(geo: str, enabled: bool) -> list[dict]:
    if not enabled:
        return []
    items = []
    try:
        r = requests.get(f"https://trends.google.com/trending/rss?geo={geo}", headers=HEADERS, timeout=12)
        r.raise_for_status()
        root = ET.fromstring(r.content)
        for node in root.findall(".//item")[:8]:
            title = (node.findtext("title") or "").strip()
            if title:
                items.append({
                    "source": f"google_trends_{geo}",
                    "license": "topic_inspiration_only",
                    "title": title,
                    "metric": "trending",
                    "url": "",
                })
    except Exception as e:
        print(f"[RESEARCH] Google Trends skipped: {e}")
    return items


def research_and_write_script(config: dict, used_topics: list[str], video_format: str = "short") -> dict:
    yt_key = os.getenv("YOUTUBE_API_KEY", "").strip()
    candidates = []
    candidates.extend(fetch_hacker_news(10))
    candidates.extend(fetch_openalex_cc0(config.get("openalex_topics", [])))
    candidates.extend(fetch_arxiv_metadata(config.get("arxiv_categories", [])))
    if config.get("enable_nasa_donki", True):
        candidates.extend(fetch_nasa_donki_space_weather())
    candidates.extend(fetch_youtube_velocity(yt_key, config.get("youtube_search_queries", [])))
    candidates.extend(
        fetch_google_trends_optional(
            config.get("target_region", "US"),
            bool(config.get("enable_google_trends_rss", False)),
        )
    )

    if not candidates:
        candidates = [{"source": "evergreen", "title": config.get("channel_niche", "AI and Science"), "metric": "fallback", "url": ""}]

    if video_format == "longform":
        target_spec = "8.5 to 9.5 minutes (~1,200 to 1,350 spoken words) across EXACTLY 10 scenes"
        title_rule = "compelling educational YouTube title under 90 chars (do NOT add #Shorts)"
        scene_count_note = "10 distinct chapter scenes (each ~120-135 spoken words with analogy, insight, and takeaway)"
    else:
        target_spec = "42 to 54 seconds (~105 to 130 spoken words) across EXACTLY 4 scenes"
        title_rule = "catchy YouTube Shorts title under 90 chars including #Shorts"
        scene_count_note = "4 distinct punchy scenes (~26-32 spoken words each)"

    is_hindi = str(config.get("kokoro_lang", "en-us")).strip().lower().startswith("hi")
    if is_hindi:
        lang_rule = (
            "Write 'hook', 'yt_title', 'yt_description', 'chapter_title', 'headline', 'subtext', "
            "and 'narration' in natural, conversational HINDI using Devanagari script (हिंदी). "
            "End spoken Hindi sentences with '।' (danda). Keep 'pixabay_query' in English keywords "
            "and keep '#Shorts' in English for Shorts titles."
        )
    else:
        lang_rule = "Write all text fields in clear, engaging English."

    default_hashtags = [str(h).strip() for h in config.get("default_hashtags", []) if str(h).strip().startswith("#")]
    hashtag_hint = " ".join(default_hashtags + (["#Shorts"] if video_format == "short" else []))
    hashtag_rule = (
        f"Include 5-8 high-reach, relevant virality hashtags at the end of yt_description "
        f"(always include relevant tags such as {hashtag_hint or '#Shorts #WorldNews #Geopolitics'}, "
        f"plus 2-3 specific topic hashtags)."
    )

    prompt = f"""
You are an original, neutral educational & current-affairs scriptwriter focused on high viewer retention and factual accuracy.
Channel niche: {config.get('channel_niche', 'Geopolitics and Current Affairs')}
Video format: {video_format} ({target_spec})
Language requirement: {lang_rule}

Grounded research candidates (public / open / CC0 / metadata APIs):
{candidates}

Topics ALREADY covered (do NOT repeat or closely paraphrase):
{used_topics[-40:]}

RULES:
- Synthesize an ORIGINAL explanation with geopolitical context, strategic implications, and clear takeaways (do not read headlines verbatim).
- Present current affairs neutrally and fairly, noting key perspectives and attributing claims to official/research sources rather than taking partisan sides.
- State only facts supported by the candidate summaries or well-established history/international relations knowledge. Never invent stats, quotes, or breaking events.
- Avoid sensationalist misinformation, defamation, medical/legal/financial advice, endorsement claims, or impersonation.
- {hashtag_rule}
- Include source_urls for any research item you directly reference.

Return ONLY valid JSON:
{{
  "topic": "short unique topic label",
  "hook": "SHORT 2-4 WORD THUMBNAIL HOOK",
  "yt_title": "{title_rule}",
  "yt_description": "3-4 sentence value-first description (no < or >) followed by a blank line and 5-8 virality hashtags",
  "tags": ["geopolitics", "current affairs", "world news", "tag4", "tag5", "tag6", "tag7", "tag8"],
  "source_urls": ["https://..."],
  "scenes": [
    {{
      "chapter_title": "Chapter name",
      "headline": "BIG 3-6 WORD VISUAL HEADLINE",
      "subtext": "Short clear takeaway line (max 14 words)",
      "narration": "exact spoken sentences for this scene (no stage directions, markdown, or emojis)",
      "pixabay_query": "2 simple abstract/object keywords (NO people, NO logos, e.g. circuit board macro)",
      "accent_hex": "#38bdf8"
    }}
  ]
}}
Generate {scene_count_note}.
""".strip()

    data = ask_json(prompt, temperature=0.7, timeout=110)
    scenes = data.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        raise ValueError("Script JSON missing non-empty 'scenes' list.")
    if not str(data.get("yt_title", "")).strip():
        raise ValueError("Script JSON missing 'yt_title'.")
    for sc in scenes:
        if not sc.get("headline") or not sc.get("narration"):
            raise ValueError("One or more scenes missing 'headline' or 'narration'.")

    data["tags"] = [str(t) for t in data.get("tags", [])] if isinstance(data.get("tags"), list) else []
    data["source_urls"] = [str(u) for u in data.get("source_urls", [])] if isinstance(data.get("source_urls"), list) else []
    return data
