---
description: Workspace rules for the $0 commercial-safe YouTube automation pipeline (yt-autopilot).
---

# yt-autopilot — Agent Rules & Architecture Constraints

## Non-Negotiable Constraints
1. **Zero Budget ($0 / No Credit Card):** Do not introduce paid APIs, paid SaaS, cloud VMs, billing-required services, or paid OpenRouter models.
2. **Commercial Safety & Copyright:** Never re-introduce:
   - `edge-tts` / Microsoft Edge Read Aloud (no commercial license). Keep `kokoro-onnx` (MIT) with Kokoro-82M weights (Apache-2.0).
   - Unauthenticated Reddit `.json` scraping (non-commercial free API / ToS restrictions).
   - Unlicensed podcast clipping or `CC BY-NC` / `ND` feeds. Keep the `ALLOWED_LICENSES` gate in `podcast_clipper.py`.
   - Third-party YouTube video downloads/reuploads. YouTube Data API v3 is for topic velocity signals and uploading only.
   - Deprecated APIs: do not use `gemini-2.5-flash` / `gemini-2.5-pro` (deprecated) or NASA legacy APOD API (retired Dec 1, 2026).
3. **Secrets Hygiene:** Never ask the user to paste raw API keys, OAuth secrets, or refresh tokens into chat. Never commit `.env`, `client_secrets.json`, `token.json`, `models/`, `cache/`, or `work/`.
4. **Monetization Defaults:** Keep `YOUTUBE_PRIVACY=unlisted` by default for quick human review before switching to public. Keep `containsSyntheticMedia` accurately set (`True` for Kokoro AI-narrated videos, `False` for authentic licensed podcast clips) and `paidProductPlacementDetails.hasPaidProductPlacement: False` explicitly declared (Nov 16, 2026 YouTube Data API requirement).

## Verified Model Defaults (Dec 2026)
- Gemini API free tier (`GEMINI_MODELS`): `gemini-3.5-flash-lite,gemini-3.8-flash,gemini-4-hydrogen`
- OpenRouter free tier (`OPENROUTER_MODELS`): `openrouter/free,google/gemma-4-31b-it:free,google/gemma-4-26b-a4b-it:free` (keep `:free` suffix only)
- Groq free dev tier (`GROQ_MODEL`): `openai/gpt-oss-120b`

## Key Technical Notes
- `video_builder.py` renders both 9:16 Shorts (1080x1920, 4 scenes) and 16:9 Long-Form (1920x1080, 10 scenes, 8.5–9.5 min).
- Keep `normalize=0` in FFmpeg `amix` so background music doesn't halve narration volume.
- Keep `stream_loop` / `-r 30` / `-video_track_timescale 15360` consistent across scene renders so `-c copy` concat succeeds cleanly.
- `thumbnail_maker.py` creates 1280x720 JPEGs for long-form uploads (requires free phone verification in YouTube Studio).
- Always validate changes locally with `DRY_RUN=true RUN_MODE=short python main.py` before running uploads or pushing to GitHub.
- Log all third-party/Pixabay/podcast provenance entries in `state/licenses_log.json`.

## Reference Files
- Read `ANTIGRAVITY_HANDOFF.md` for full conversation history, rejected alternatives, GitHub Secrets matrix, and monetization/compliance notes.
- Invoke `.agents/skills/setup-yt-autopilot/SKILL.md` for step-by-step setup and troubleshooting.
