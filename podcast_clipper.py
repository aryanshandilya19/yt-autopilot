import textwrap
import xml.etree.ElementTree as ET
from pathlib import Path
import requests
import soundfile as sf
from PIL import Image, ImageDraw
from llm_router import ask_json
from tts_kokoro import get_whisper_model
from video_builder import get_audio_duration, load_font, run_cmd, write_ass_captions

ALLOWED_LICENSES = {"owned", "cc0", "public_domain", "cc-by", "cc-by-sa", "written_permission"}


def pick_next_permitted_episode(feeds: list[dict], used_ids: list[str]) -> dict | None:
    for entry in feeds:
        if not isinstance(entry, dict):
            print("[PODCAST] Skipping entry (must be dict with license_type).")
            continue
        lic = str(entry.get("license_type", "")).strip().lower()
        if lic not in ALLOWED_LICENSES:
            print(f"[PODCAST] BLOCKED '{entry.get('name', 'unknown')}': license_type='{lic}' not approved.")
            continue
        feed_url = str(entry.get("rss_url", "")).strip()
        if not feed_url:
            continue
        try:
            r = requests.get(feed_url, timeout=20, headers={"User-Agent": "Mozilla/5.0 DeepSignalBot/3.0"})
            r.raise_for_status()
            root = ET.fromstring(r.content)
            channel_title = entry.get("name") or (root.findtext("./channel/title") or "Podcast").strip()
            for item in root.findall("./channel/item"):
                enc = item.find("enclosure")
                if enc is None or not enc.attrib.get("url"):
                    continue
                ep_guid = (item.findtext("guid") or enc.attrib["url"]).strip()
                if ep_guid in used_ids:
                    continue
                return {
                    "guid": ep_guid,
                    "show": channel_title,
                    "title": (item.findtext("title") or "Episode").strip(),
                    "audio_url": enc.attrib["url"].strip(),
                    "ep_link": (item.findtext("link") or feed_url).strip(),
                    "author": entry.get("author") or channel_title,
                    "license_type": lic,
                    "license_url": entry.get("license_url", ""),
                    "permission_ref": entry.get("permission_ref", ""),
                }
        except Exception as e:
            print(f"[PODCAST] Feed error ({feed_url}): {e}")
    return None


def _build_tasl_credit(ep: dict) -> str:
    if ep["license_type"] == "owned":
        return f"Original clip from {ep['show']} — {ep['title']}."
    parts = [f'Audio clip: "{ep["title"]}" by {ep["author"]} ({ep["show"]})']
    if ep["ep_link"]:
        parts.append(f"Source: {ep['ep_link']}")
    lic_label = ep["license_type"].upper()
    if ep["license_url"]:
        parts.append(f"License: {lic_label} ({ep['license_url']})")
    else:
        parts.append(f"License: {lic_label} {ep.get('permission_ref', '')}".strip())
    return "\n".join(parts)


def build_podcast_clip(config: dict, used_episodes: list[str], work_dir: Path) -> tuple[Path | None, dict | None]:
    ep = pick_next_permitted_episode(config.get("podcast_rss_feeds", []), used_episodes)
    if not ep:
        return None, None

    w, h = 1080, 1920
    work_dir.mkdir(parents=True, exist_ok=True)
    raw_mp3 = work_dir / "raw.mp3"
    wav_16k = work_dir / "16k.wav"
    clip_wav = work_dir / "clip.wav"
    ass_path = work_dir / "captions.ass"
    bg_png = work_dir / "bg.png"
    final_mp4 = work_dir / "final_video.mp4"

    with requests.get(ep["audio_url"], stream=True, timeout=30) as r:
        r.raise_for_status()
        written = 0
        with open(raw_mp3, "wb") as f:
            for chunk in r.iter_content(1024 * 512):
                if chunk:
                    f.write(chunk)
                    written += len(chunk)
                    if written >= 90 * 1024 * 1024:
                        break

    max_sec = int(config.get("max_podcast_minutes_to_scan", 30)) * 60
    run_cmd(["ffmpeg", "-y", "-i", str(raw_mp3), "-t", str(max_sec), "-ac", "1", "-ar", "16000", str(wav_16k)])
    scanned_dur = get_audio_duration(wav_16k)

    model = get_whisper_model(config.get("whisper_model", "base"))
    audio_16k, _ = sf.read(str(wav_16k), dtype="float32")
    segs, _ = model.transcribe(audio_16k, word_timestamps=True, vad_filter=True)
    all_words, lines, chars = [], [], 0
    for seg in segs:
        if seg.words:
            for wd in seg.words:
                txt = wd.word.strip()
                if txt:
                    all_words.append({"text": txt, "start": float(wd.start), "end": float(wd.end)})
        line = f"[{seg.start:.1f}-{seg.end:.1f}] {seg.text.strip()}"
        if chars + len(line) < 16000:
            lines.append(line)
            chars += len(line) + 1

    if not lines:
        raise RuntimeError("No speech detected in podcast episode.")

    pick = ask_json(f"""
Pick ONE self-contained educational highlight (35-56 seconds) from '{ep['show']}' - '{ep['title']}'.
Transcript (seconds 0 to {scanned_dur:.0f}):
{chr(10).join(lines)}
Return ONLY valid JSON:
{{"start_sec": 60.0, "end_sec": 110.0, "hook_title": "4-7 WORD HOOK", "yt_title": "Under 90 chars with #Shorts", "yt_description": "2 sentence original takeaway + hashtags", "tags": ["education", "shorts"]}}
""", temperature=0.35)

    start_s = max(0.0, min(float(pick["start_sec"]), max(scanned_dur - 20.0, 0.0)))
    end_s = float(pick["end_sec"])
    if end_s <= start_s:
        end_s = start_s + 45.0
    end_s = min(max(end_s, start_s + 25.0), start_s + 56.0, scanned_dur)
    dur = max(end_s - start_s, 10.0)

    clip_words = [
        {"text": wd["text"], "start": wd["start"] - start_s, "end": wd["end"] - start_s}
        for wd in all_words
        if start_s <= wd["start"] <= end_s
    ]
    write_ass_captions(clip_words, ass_path, w, h, is_longform=False)

    run_cmd([
        "ffmpeg", "-y", "-ss", f"{start_s:.2f}", "-t", f"{dur:.2f}",
        "-i", str(raw_mp3), "-ar", "44100", "-ac", "2", str(clip_wav),
    ])

    img = Image.new("RGB", (w, h), (12, 16, 30))
    draw = ImageDraw.Draw(img)
    for y in range(0, h, 4):
        t = y / h
        draw.rectangle([0, y, w, y + 4], fill=(int(12 + t * 18), int(16 + t * 12), int(30 + t * 38)))
    draw.rounded_rectangle([70, 140, w - 70, 1780], radius=36, outline=(56, 189, 248), width=4)
    draw.text((115, 220), ep["show"].upper()[:32], font=load_font(34, True), fill=(56, 189, 248))
    y_cur = 340
    for ln in textwrap.wrap(pick["hook_title"].upper(), width=17)[:4]:
        draw.text((115, y_cur), ln, font=load_font(74, True), fill=(255, 255, 255))
        y_cur += 92
    img.save(bg_png)

    fc = (
        f"[1:a]showwaves=s=860x180:mode=cline:colors=0xfacc15@0.95:rate=30,format=yuva420p[sw];"
        f"[0:v][sw]overlay=(W-w)/2:930[v1];"
        f"[2:v]format=rgba[bar];"
        f"[v1][bar]overlay=x='-W+W*min(t/{dur:.2f},1)':y=H-18:shortest=1[v2];"
        f"[v2]ass=captions.ass[vout]"
    )
    run_cmd([
        "ffmpeg", "-y", "-loop", "1", "-t", f"{dur:.2f}", "-i", bg_png.name,
        "-i", clip_wav.name, "-f", "lavfi", "-i", f"color=c=0xfacc15:s={w}x18:r=30:d={dur + 1:.2f}",
        "-filter_complex", fc, "-map", "[vout]", "-map", "1:a", "-t", f"{dur:.2f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
        "-ar", "44100", "-ac", "2", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", final_mp4.name,
    ], cwd=work_dir)

    desc = f"{pick['yt_description'].strip()}\n\n{_build_tasl_credit(ep)}"
    return final_mp4, {
        "guid": ep["guid"],
        "topic": f"Podcast: {ep['title']}",
        "yt_title": pick["yt_title"],
        "yt_description": desc,
        "tags": pick.get("tags", ["shorts"]),
        "license_record": ep,
    }
