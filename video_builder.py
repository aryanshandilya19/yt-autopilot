import hashlib
import json
import math
import os
import random
import subprocess
import textwrap
import time
from pathlib import Path
import requests
from PIL import Image, ImageDraw, ImageFont
from tts_kokoro import synthesize_and_align

CACHE_DIR = Path("cache/pixabay")


def run_cmd(cmd: list[str], cwd: Path | None = None):
    print(f"[FFMPEG] {' '.join(cmd[:8])} ...")
    res = subprocess.run(cmd, cwd=str(cwd) if cwd else None, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Command failed:\n{res.stderr[-1500:]}")
    return res


def load_font(size: int, bold: bool = True):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/segoeuib.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return ImageFont.load_default()


def get_audio_duration(audio_path: Path) -> float:
    res = run_cmd([
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(audio_path),
    ])
    return max(float(res.stdout.strip()), 1.0)


def _fmt_ass_time(sec: float) -> str:
    sec = max(0.0, sec)
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    cs = min(int(round((sec - int(sec)) * 100)), 99)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def get_caption_font(lang: str = "en-us") -> str:
    if str(lang).strip().lower().startswith("hi"):
        return "Nirmala UI" if os.name == "nt" else "Noto Sans Devanagari"
    return "DejaVu Sans"


def _ass_color_rgb(rgb: tuple[int, int, int]) -> str:
    return f"&H00{rgb[2]:02X}{rgb[1]:02X}{rgb[0]:02X}"


def _clean_ass_text(s: str) -> str:
    return str(s).replace("{", "").replace("}", "").replace("\\", "").strip()


def burn_ass_text_on_image(
    base_png: Path,
    out_png: Path,
    w: int,
    h: int,
    items: list[dict],
    font_name: str,
    is_jpg: bool = False,
):
    """Burns complex-script (e.g. Devanagari) text onto an image via FFmpeg libass (HarfBuzz shaping)."""
    styles = []
    events = []
    for idx, it in enumerate(items):
        name = f"S{idx}"
        size = int(it["size"])
        bold = -1 if it.get("bold", True) else 0
        color = _ass_color_rgb(it.get("color", (255, 255, 255)))
        outline = int(it.get("outline", 0))
        shadow = int(it.get("shadow", 0))
        styles.append(
            f"Style: {name},{font_name},{size},{color},&H0000FFFF,&H00000000,&H96000000,"
            f"{bold},0,0,0,100,100,0,0,1,{outline},{shadow},7,0,0,0,1"
        )
        wrapped = textwrap.wrap(_clean_ass_text(it["text"]), width=int(it.get("wrap", 24)))[: int(it.get("max_lines", 3))]
        txt = r"\N".join(wrapped)
        x, y = int(it["x"]), int(it["y"])
        events.append(f"Dialogue: 0,0:00:00.00,0:00:05.00,{name},,0,0,0,,{{\\an7\\pos({x},{y})}}{txt}")

    ass_file = out_png.with_suffix(".ass")
    ass_content = (
        f"[Script Info]\nScriptType: v4.00+\nPlayResX: {w}\nPlayResY: {h}\nWrapStyle: 2\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        + "\n".join(styles)
        + "\n\n[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        + "\n".join(events)
        + "\n"
    )
    ass_file.write_text(ass_content, encoding="utf-8-sig")

    cmd = ["ffmpeg", "-y", "-i", base_png.name, "-vf", f"ass={ass_file.name}", "-frames:v", "1"]
    if is_jpg:
        cmd.extend(["-q:v", "3"])
    cmd.append(out_png.name)
    run_cmd(cmd, cwd=out_png.parent)
    ass_file.unlink(missing_ok=True)


def write_ass_captions(
    words: list[dict],
    out_path: Path,
    width: int,
    height: int,
    is_longform: bool = False,
    font_name: str = "DejaVu Sans",
):
    font_size = 50 if is_longform else 68
    margin_v = 72 if is_longform else 440
    chunk_size = 7 if is_longform else 3

    spacing = 0 if font_name != "DejaVu Sans" else 1
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font_name},{font_size},&H00FFFFFF,&H0000FFFF,&H00000000,&H96000000,-1,0,0,0,100,100,{spacing},0,1,4,2,2,80,80,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    clean = [
        {
            "text": str(w["text"]).replace("{", "").replace("}", "").replace("\n", " ").strip().upper(),
            "start": float(w["start"]),
            "end": max(float(w["end"]), float(w["start"]) + 0.08),
        }
        for w in words
        if str(w.get("text", "")).strip()
    ]

    for i in range(0, len(clean), chunk_size):
        chunk = clean[i : i + chunk_size]
        for active_idx, active_w in enumerate(chunk):
            ev_start = active_w["start"]
            ev_end = chunk[active_idx + 1]["start"] if active_idx + 1 < len(chunk) else active_w["end"] + 0.05
            parts = []
            for j, cw in enumerate(chunk):
                if j == active_idx:
                    parts.append(r"{\c&H0000FFFF&\fscx106\fscy106}" + cw["text"] + r"{\c&H00FFFFFF&\fscx100\fscy100}")
                else:
                    parts.append(cw["text"])
            lines.append(
                f"Dialogue: 0,{_fmt_ass_time(ev_start)},{_fmt_ass_time(ev_end)},Default,,0,0,0,,{' '.join(parts)}\n"
            )
    out_path.write_text("".join(lines), encoding="utf-8-sig")


def _hex_to_rgb(hex_color: str, fallback=(56, 189, 248)) -> tuple[int, int, int]:
    h = (hex_color or "").lstrip("#")
    if len(h) != 6:
        return fallback
    try:
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    except ValueError:
        return fallback


def make_original_card_png(headline: str, subtext: str, brand_tag: str, accent_hex: str, index: int, w: int, h: int, out_png: Path, lang: str = "en-us"):
    accent = _hex_to_rgb(accent_hex)
    img = Image.new("RGB", (w, h), (10, 14, 26))
    draw = ImageDraw.Draw(img)

    for y in range(0, h, 4):
        t = y / h
        draw.rectangle(
            [0, y, w, y + 4],
            fill=(
                min(int(10 + t * accent[0] * 0.16), 255),
                min(int(14 + t * accent[1] * 0.16), 255),
                min(int(28 + t * accent[2] * 0.22), 255),
            ),
        )

    is_wide = w > h
    if is_wide:
        draw.ellipse([w - 380, -80, w + 120, 420], fill=(int(15 + accent[0] * 0.15), int(20 + accent[1] * 0.15), int(38 + accent[2] * 0.20)))
        draw.ellipse([-120, h - 300, 320, h + 140], fill=(int(12 + accent[0] * 0.10), int(18 + accent[1] * 0.10), int(34 + accent[2] * 0.14)))
        badge_box = [100, 95, 530, 160]
        head_x, head_y, head_sz, wrap_w = 148, 285, 82, 26
        sub_sz, sub_wrap = 40, 48
        bar_box = [100, 275, 116, 610]
    else:
        draw.ellipse([w - 340, 40, w + 160, 540], fill=(int(15 + accent[0] * 0.15), int(20 + accent[1] * 0.15), int(38 + accent[2] * 0.20)))
        draw.ellipse([-180, 1220, 440, 1840], fill=(int(12 + accent[0] * 0.10), int(18 + accent[1] * 0.10), int(34 + accent[2] * 0.14)))
        badge_box = [80, 170, 530, 240]
        head_x, head_y, head_sz, wrap_w = 128, 480, 86, 15
        sub_sz, sub_wrap = 46, 28
        bar_box = [80, 470, 96, 860]

    draw.rounded_rectangle(badge_box, radius=32, fill=accent)
    draw.text((badge_box[0] + 30, badge_box[1] + 13), f"{brand_tag[:16]}  •  {index + 1:02d}", font=load_font(32, True), fill=(10, 14, 26))
    draw.rounded_rectangle(bar_box, radius=8, fill=accent)

    if str(lang).strip().lower().startswith("hi"):
        base_png = out_png.with_name(out_png.stem + "_base.png")
        img.save(base_png)
        sub_y = bar_box[3] - 90 if is_wide else 900
        burn_ass_text_on_image(
            base_png,
            out_png,
            w,
            h,
            [
                {"text": headline, "x": head_x, "y": head_y, "size": head_sz + 8, "bold": True, "color": (255, 255, 255), "wrap": wrap_w + 4, "max_lines": 3, "shadow": 2},
                {"text": subtext, "x": head_x, "y": sub_y, "size": sub_sz + 8, "bold": False, "color": (203, 213, 225), "wrap": sub_wrap + 6, "max_lines": 3, "shadow": 1},
            ],
            font_name=get_caption_font(lang),
        )
        base_png.unlink(missing_ok=True)
        return

    head_font = load_font(head_sz, True)
    y_cur = head_y
    for line in textwrap.wrap(headline.upper(), width=wrap_w)[:4]:
        draw.text((head_x, y_cur), line, font=head_font, fill=(255, 255, 255))
        y_cur += int(head_sz * 1.2)

    sub_font = load_font(sub_sz, False)
    y_sub = max(y_cur + 42, bar_box[3] - 90 if is_wide else 920)
    for line in textwrap.wrap(subtext, width=sub_wrap)[:3]:
        draw.text((head_x, y_sub), line, font=sub_font, fill=(203, 213, 225))
        y_sub += int(sub_sz * 1.35)

    img.save(out_png)


def make_broll_overlay_png(headline: str, subtext: str, brand_tag: str, accent_hex: str, index: int, w: int, h: int, out_png: Path, lang: str = "en-us"):
    accent = _hex_to_rgb(accent_hex)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    is_hi = str(lang).strip().lower().startswith("hi")

    if w > h:
        panel = [80, 72, w - 80, 390]
        draw.rounded_rectangle(panel, radius=28, fill=(10, 14, 26, 180))
        draw.text((120, 102), f"{brand_tag[:16]}  •  {index + 1:02d}", font=load_font(28, True), fill=accent + (255,))
        if is_hi:
            base_png = out_png.with_name(out_png.stem + "_base.png")
            img.save(base_png)
            burn_ass_text_on_image(
                base_png, out_png, w, h,
                [
                    {"text": headline, "x": 120, "y": 148, "size": 62, "bold": True, "color": (255, 255, 255), "wrap": 36, "max_lines": 2, "shadow": 2},
                    {"text": subtext, "x": 120, "y": 292, "size": 36, "bold": False, "color": (226, 232, 240), "wrap": 62, "max_lines": 2, "shadow": 1},
                ],
                font_name=get_caption_font(lang),
            )
            base_png.unlink(missing_ok=True)
            return
        y_cur = 148
        for line in textwrap.wrap(headline.upper(), width=32)[:2]:
            draw.text((120, y_cur), line, font=load_font(56, True), fill=(255, 255, 255, 255))
            y_cur += 66
        y_sub = max(y_cur + 12, 290)
        for line in textwrap.wrap(subtext, width=58)[:2]:
            draw.text((120, y_sub), line, font=load_font(30, False), fill=(226, 232, 240, 255))
            y_sub += 40
    else:
        panel = [65, 160, w - 65, 620]
        draw.rounded_rectangle(panel, radius=32, fill=(10, 14, 26, 180))
        draw.text((105, 198), f"{brand_tag[:16]}  •  {index + 1:02d}", font=load_font(32, True), fill=accent + (255,))
        if is_hi:
            base_png = out_png.with_name(out_png.stem + "_base.png")
            img.save(base_png)
            burn_ass_text_on_image(
                base_png, out_png, w, h,
                [
                    {"text": headline, "x": 105, "y": 262, "size": 70, "bold": True, "color": (255, 255, 255), "wrap": 22, "max_lines": 3, "shadow": 2},
                    {"text": subtext, "x": 105, "y": 500, "size": 40, "bold": False, "color": (226, 232, 240), "wrap": 36, "max_lines": 2, "shadow": 1},
                ],
                font_name=get_caption_font(lang),
            )
            base_png.unlink(missing_ok=True)
            return
        y_cur = 262
        for line in textwrap.wrap(headline.upper(), width=17)[:3]:
            draw.text((105, y_cur), line, font=load_font(64, True), fill=(255, 255, 255, 255))
            y_cur += 76
        y_sub = max(y_cur + 16, 500)
        for line in textwrap.wrap(subtext, width=32)[:2]:
            draw.text((105, y_sub), line, font=load_font(34, False), fill=(226, 232, 240, 255))
            y_sub += 44

    img.save(out_png)


def fetch_pixabay_clip_cached(query: str, out_mp4: Path, api_key: str) -> dict | None:
    if not api_key or not query:
        return None
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_key = hashlib.md5(query.lower().strip().encode()).hexdigest()
    meta_cache = CACHE_DIR / f"{cache_key}.json"

    try:
        if meta_cache.exists() and (time.time() - meta_cache.stat().st_mtime) < 86400:
            hits = json.loads(meta_cache.read_text(encoding="utf-8"))
        else:
            r = requests.get(
                "https://pixabay.com/api/videos/",
                params={"key": api_key, "q": query, "video_type": "animation", "per_page": 6, "safesearch": "true"},
                timeout=15,
            )
            r.raise_for_status()
            hits = r.json().get("hits", [])
            meta_cache.write_text(json.dumps(hits), encoding="utf-8")

        for hit in hits:
            vids = hit.get("videos", {})
            chosen = vids.get("medium") or vids.get("small")
            url = chosen.get("url") if isinstance(chosen, dict) else None
            if url:
                vr = requests.get(url, stream=True, timeout=30)
                vr.raise_for_status()
                with open(out_mp4, "wb") as f:
                    for chunk in vr.iter_content(chunk_size=1024 * 256):
                        if chunk:
                            f.write(chunk)
                if out_mp4.stat().st_size > 100_000:
                    return {
                        "source": "pixabay",
                        "asset_id": hit.get("id"),
                        "page_url": hit.get("pageURL"),
                        "contributor": hit.get("user"),
                        "license": "Pixabay Content License (commercial OK; no indemnification)",
                        "downloaded_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    }
    except Exception as e:
        print(f"[PIXABAY] Fallback to original graphic card for '{query}': {e}")
    return None


def _pick_music_file(music_dir: str) -> Path | None:
    p = Path(music_dir)
    if not p.exists():
        return None
    tracks = [f for f in p.iterdir() if f.suffix.lower() in {".mp3", ".wav", ".m4a"}]
    return random.choice(tracks) if tracks else None


def build_video(script_data: dict, config: dict, work_dir: Path, video_format: str = "short") -> tuple[Path, list[dict], str]:
    work_dir.mkdir(parents=True, exist_ok=True)
    is_longform = video_format == "longform"
    w, h = (1920, 1080) if is_longform else (1080, 1920)

    scenes = script_data["scenes"]
    pixabay_key = os.getenv("PIXABAY_API_KEY", "").strip() if config.get("use_pixabay_broll", True) else ""
    brand_tag = config.get("brand_tag", "DEEP SIGNAL")
    lang = config.get("kokoro_lang", "en-us")

    clip_files, audio_files, all_words, provenance, chapter_lines = [], [], [], [], []
    running_t = 0.0

    for i, sc in enumerate(scenes):
        narration = (sc.get("narration") or sc.get("subtext") or "").strip()
        if not narration:
            continue

        sc_wav = work_dir / f"scene_{i}.wav"
        sc_words = synthesize_and_align(
            text=narration,
            wav_path=sc_wav,
            model_path=config.get("kokoro_model_path", "models/kokoro-v1.0.onnx"),
            voices_path=config.get("kokoro_voices_path", "models/voices-v1.0.bin"),
            voice=config.get("kokoro_voice", "af_heart"),
            lang=config.get("kokoro_lang", "en-us"),
            speed=float(config.get("kokoro_speed", 1.02)),
            whisper_model=config.get("whisper_model", "base"),
        )
        sc_dur = get_audio_duration(sc_wav)
        for wd in sc_words:
            all_words.append({"text": wd["text"], "start": wd["start"] + running_t, "end": wd["end"] + running_t})

        mm, ss = divmod(int(running_t), 60)
        chapter_lines.append(f"{mm:02d}:{ss:02d} {sc.get('chapter_title') or sc['headline']}")
        audio_files.append(sc_wav)

        clip_out = work_dir / f"scene_{i}.mp4"
        raw_broll = work_dir / f"broll_{i}.mp4"
        prov = fetch_pixabay_clip_cached(sc.get("pixabay_query", ""), raw_broll, pixabay_key) if i % 2 == 1 else None

        common_v_args = [
            "-an", "-r", "30", "-video_track_timescale", "15360",
            "-c:v", "libx264", "-profile:v", "main", "-preset", "veryfast", "-crf", "23",
            "-pix_fmt", "yuv420p",
        ]

        if prov:
            provenance.append(prov)
            ov_png = work_dir / f"overlay_{i}.png"
            make_broll_overlay_png(sc["headline"], sc.get("subtext", ""), brand_tag, sc.get("accent_hex", "#38bdf8"), i, w, h, ov_png, lang=lang)
            run_cmd([
                "ffmpeg", "-y", "-stream_loop", "-1", "-i", str(raw_broll), "-i", str(ov_png),
                "-t", f"{sc_dur:.2f}",
                "-filter_complex",
                f"[0:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},eq=brightness=-0.12:saturation=1.1,fps=30[bg];[bg][1:v]overlay=0:0,format=yuv420p[v]",
                "-map", "[v]", *common_v_args, str(clip_out),
            ])
        else:
            card_png = work_dir / f"card_{i}.png"
            make_original_card_png(sc["headline"], sc.get("subtext", ""), brand_tag, sc.get("accent_hex", "#38bdf8"), i, w, h, card_png, lang=lang)
            frames = max(int(math.ceil(sc_dur * 30)), 30)
            denom = max(frames - 1, 1)
            run_cmd([
                "ffmpeg", "-y", "-i", str(card_png),
                "-vf",
                f"zoompan=z='min(1.0+0.07*on/{denom},1.07)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={w}x{h}:fps=30,format=yuv420p",
                "-t", f"{sc_dur:.2f}", *common_v_args, str(clip_out),
            ])

        clip_files.append(clip_out)
        running_t += sc_dur

    if not clip_files:
        raise RuntimeError("No video scenes were rendered.")

    v_concat = work_dir / "v_concat.txt"
    v_concat.write_text("".join(f"file '{c.name}'\n" for c in clip_files), encoding="utf-8")
    merged_bg = work_dir / "merged_bg.mp4"
    run_cmd(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", v_concat.name, "-c", "copy", merged_bg.name], cwd=work_dir)

    a_concat = work_dir / "a_concat.txt"
    a_concat.write_text("".join(f"file '{a.name}'\n" for a in audio_files), encoding="utf-8")
    merged_wav = work_dir / "merged_voice.wav"
    run_cmd(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", a_concat.name, "-c", "copy", merged_wav.name], cwd=work_dir)

    total_dur = get_audio_duration(merged_wav)
    ass_path = work_dir / "captions.ass"
    write_ass_captions(all_words, ass_path, w, h, is_longform=is_longform, font_name=get_caption_font(lang))

    final_mp4 = work_dir / "final_video.mp4"
    wave_w, wave_h, wave_y, bar_h = (1200, 70, 865, 12) if is_longform else (880, 90, 1530, 14)

    music_file = _pick_music_file(config.get("background_music_dir", "assets/music"))
    inputs = [
        "-i", merged_bg.name,
        "-i", merged_wav.name,
        "-f", "lavfi", "-i", f"color=c=0x38bdf8:s={w}x{bar_h}:r=30:d={total_dur + 1:.2f}",
    ]
    if music_file:
        inputs.extend(["-stream_loop", "-1", "-i", str(music_file.resolve())])
        audio_mix = (
            f"[3:a]volume=0.07,afade=t=out:st={max(total_dur - 2.0, 0):.2f}:d=2[bgm];"
            f"[1:a][bgm]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[aout]"
        )
        audio_map = "[aout]"
    else:
        audio_mix = ""
        audio_map = "1:a"

    video_fc = (
        f"[1:a]showwaves=s={wave_w}x{wave_h}:mode=cline:colors=0x38bdf8@0.9:rate=30,format=yuva420p[sw];"
        f"[0:v][sw]overlay=(W-w)/2:{wave_y}[v1];"
        f"[2:v]format=rgba[bar];"
        f"[v1][bar]overlay=x='-W+W*min(t/{total_dur:.2f},1)':y=H-{bar_h}:shortest=1[v2];"
        f"[v2]ass=captions.ass[vout]"
    )
    full_fc = f"{video_fc};{audio_mix}" if audio_mix else video_fc

    run_cmd([
        "ffmpeg", "-y", *inputs,
        "-filter_complex", full_fc,
        "-map", "[vout]", "-map", audio_map,
        "-t", f"{total_dur:.2f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
        "-ar", "44100", "-ac", "2", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
        final_mp4.name,
    ], cwd=work_dir)

    chapters_block = "\n".join(chapter_lines) if (is_longform and len(chapter_lines) >= 3) else ""
    return final_mp4, provenance, chapters_block
