import json
import os
import shutil
import time
from pathlib import Path
from dotenv import load_dotenv
from podcast_clipper import build_podcast_clip
from researcher import research_and_write_script
from thumbnail_maker import make_thumbnail
from video_builder import build_video
from youtube_uploader import upload_video

BASE_DIR = Path(__file__).parent
WORK_DIR = BASE_DIR / "work"
STATE_FILE = BASE_DIR / "state" / "history.json"
LICENSE_LOG = BASE_DIR / "state" / "licenses_log.json"
CONFIG_FILE = BASE_DIR / "config.json"


def load_json(path: Path, default):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def save_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def main():
    load_dotenv()
    config = load_json(CONFIG_FILE, {})
    history = load_json(
        STATE_FILE,
        {"topics_used": [], "episodes_used": [], "published_videos": [], "run_index": 0},
    )
    lic_log = load_json(LICENSE_LOG, [])

    dry_run = os.getenv("DRY_RUN", "false").strip().lower() in {"1", "true", "yes"}
    override = os.getenv("RUN_MODE", "auto").strip().lower()
    if override == "auto":
        sched = config.get("format_schedule", ["short", "longform"])
        mode = sched[history.get("run_index", 0) % len(sched)]
    else:
        mode = override

    if mode not in {"short", "longform", "podcast_clip"}:
        raise ValueError(f"Unsupported RUN_MODE: {mode}")

    print(f"[PIPELINE] Mode={mode} | DRY_RUN={dry_run}")
    if WORK_DIR.exists():
        shutil.rmtree(WORK_DIR)
    WORK_DIR.mkdir(parents=True, exist_ok=True)

    video_path, thumb_path, prov_entries, meta, is_synthetic = None, None, [], {}, True

    if mode == "podcast_clip":
        video_path, meta = build_podcast_clip(config, history.get("episodes_used", []), WORK_DIR)
        if video_path is None:
            print("[PIPELINE] No approved commercial podcast available; switching to short.")
            mode = "short"
        else:
            is_synthetic = False
            prov_entries = [meta.pop("license_record", {})]

    if mode in {"short", "longform"}:
        script = research_and_write_script(config, history.get("topics_used", []), video_format=mode)
        video_path, prov_entries, chapters = build_video(script, config, WORK_DIR, video_format=mode)

        if mode == "longform":
            first_scene = script["scenes"][0]
            thumb_path = make_thumbnail(
                hook_text=script.get("hook") or first_scene["headline"],
                subtitle=first_scene.get("subtext", ""),
                brand_tag=config.get("brand_tag", "DEEP SIGNAL"),
                accent_hex=first_scene.get("accent_hex", "#38bdf8"),
                out_jpg=WORK_DIR / "thumbnail.jpg",
                lang=config.get("kokoro_lang", "en-us"),
            )

        desc = script["yt_description"].strip()
        required_tags = [str(h).strip() for h in config.get("default_hashtags", []) if str(h).strip().startswith("#")]
        if mode == "short":
            required_tags.append("#Shorts")
        missing_tags = [h for h in required_tags if h.lower() not in desc.lower()]
        if missing_tags:
            desc += f"\n\n{' '.join(missing_tags)}"
        if chapters:
            desc += f"\n\nChapters:\n{chapters}"
        sources = [u for u in script.get("source_urls", []) if str(u).startswith("http")][:5]
        if sources:
            desc += "\n\nSources:\n" + "\n".join(sources)
        if config.get("background_music_credit"):
            desc += f"\n\nMusic:\n{config['background_music_credit']}"
        if config.get("affiliate_cta_block"):
            desc += f"\n\n{config['affiliate_cta_block'].strip()}"

        meta = {
            "topic": script["topic"],
            "yt_title": script["yt_title"],
            "yt_description": desc,
            "tags": script.get("tags", []),
        }
        is_synthetic = True

    if dry_run:
        preview = {
            "mode": mode,
            "title": meta["yt_title"],
            "description": meta["yt_description"],
            "tags": meta["tags"],
            "video_path": str(video_path),
            "thumbnail_path": str(thumb_path) if thumb_path else None,
            "assets": prov_entries,
        }
        save_json(WORK_DIR / "metadata_preview.json", preview)
        print(f"[DRY RUN] Finished! Inspect {video_path} and work/metadata_preview.json")
        return

    privacy = os.getenv("YOUTUBE_PRIVACY", "unlisted").strip()
    video_id = upload_video(
        video_path=video_path,
        title=meta["yt_title"],
        description=meta["yt_description"],
        tags=meta["tags"],
        category_id=config.get("youtube_category_id", "27"),
        privacy_status=privacy,
        contains_synthetic_media=is_synthetic,
        video_format=mode,
        thumb_path=thumb_path,
    )

    if mode == "podcast_clip" and meta.get("guid"):
        history.setdefault("episodes_used", []).append(meta["guid"])
    else:
        history.setdefault("topics_used", []).append(meta["topic"])

    history.setdefault("published_videos", []).append({
        "video_id": video_id,
        "mode": mode,
        "title": meta["yt_title"],
        "privacy": privacy,
    })
    history["run_index"] = history.get("run_index", 0) + 1
    save_json(STATE_FILE, history)

    lic_log.append({
        "video_id": video_id,
        "mode": mode,
        "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "assets": prov_entries,
    })
    save_json(LICENSE_LOG, lic_log)

    shutil.rmtree(WORK_DIR, ignore_errors=True)
    print(f"[PIPELINE] Done! Uploaded {video_id} ({privacy}). Review in YouTube Studio before publishing.")


if __name__ == "__main__":
    main()
