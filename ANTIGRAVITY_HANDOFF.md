# yt-autopilot — Full Context Handoff for Google Antigravity

## Project Goal
A **₹0 / $0, no-credit-card**, **commercial-safe, copyright-compliant** automated YouTube pipeline that:
1. Researches fresh, trending/educational topics using free public/CC0/metadata APIs.
2. Switches automatically across multiple free LLM providers/models on HTTP 429, 5xx, 4xx, or malformed JSON.
3. Renders **9:16 animated Shorts** (42–54s), **16:9 long-form explainers** (8.5–9.5 min with custom 1280×720 thumbnails for mid-roll ads), and **license-gated podcast clips**.
4. Uploads headlessly to YouTube via OAuth 2.0 (default `unlisted` for review) on a GitHub Actions schedule (4×/week: Sun, Mon, Wed, Fri at 12:30 UTC / 6:00 PM IST).
5. Persists published history (`state/history.json`) and asset provenance (`state/licenses_log.json`).

## Design Decisions & Audit Trail (What Was Replaced and Why)
| Old Option (Removed) | Reason Removed | Current Replacement |
|---|---|---|
| `edge-tts` (Microsoft Edge Read Aloud) | No commercial license rights granted by Microsoft | **Kokoro-82M** (`kokoro-onnx` MIT + weights Apache-2.0, local CPU) |
| Reddit `.json` scraping | Free Data API is non-commercial; paid API reported ~$0.24/1k calls; ToS limits | **Hacker News API** + **OpenAlex API** (CC0) + **arXiv metadata API** (1 req/3s) + **NASA DONKI API** |
| Random podcast clipping | Copyright infringement risk; India fair dealing narrower than US fair use; reused-content risk | **Strict License Gate** (`owned`, `cc0`, `public_domain`, `cc-by`, `cc-by-sa`, `written_permission`) + automated **TASL** attribution |
| Blind Pexels / Pixabay music | New Pexels API key issuance paused; Pixabay music can trigger Content ID; no indemnification | Original **Pillow/FFmpeg motion graphics** + optional **Pixabay Videos** (24h cached + provenance logged) + manual **YouTube Audio Library** MP3s |
| Shorts-only pipeline | Low Shorts RPM in India (~$0.008 avg) & stricter 2027 Shorts Pool bar | Dual format: `["short", "longform", "short", "short"]` (long-form 8+ min enables mid-roll ads) |
| Legacy NASA APOD API | Retired Dec 1, 2026 | **NASA DONKI FLR API** (`api.nasa.gov/DONKI/FLR`) |
| `gemini-2.5-flash` / `2.5-pro` | Deprecated | `gemini-3.5-flash-lite`, `gemini-3.8-flash`, `gemini-4-hydrogen` |
| Unreviewed auto-public spam | YouTube *inauthentic content* demonetization policy (July 2025 rename) | Default `YOUTUBE_PRIVACY=unlisted` for brief human check + original commentary |

## Bug Fixes Already Applied in This Bundle
- Fixed `thumbnail_maker.py` subtitle overlap bug (`y_sub` moved outside the `for` loop).
- Updated `OPENROUTER_MODELS` default in `llm_router.py` and `.env.example` to include verified Dec 2026 free models (`openrouter/free`, `google/gemma-4-31b-it:free`, `google/gemma-4-26b-a4b-it:free`).
- Rolling 180-day OpenAlex date window (avoids empty results in January).
- `normalize=0` in FFmpeg `amix` (keeps narration loud under background music).
- Single-frame FFmpeg `zoompan` + matched `-r 30` / `-video_track_timescale 15360` for clean `-c copy` concat.
- Full-bitrate slicing directly from `raw.mp3` in `podcast_clipper.py`.
- `DRY_RUN=true` local inspection mode.

## GitHub Secrets & Variables Matrix
Enter under **GitHub Repo → Settings → Secrets and variables → Actions**:

| Name | Kind | Required? | Source ($0, no card) |
|---|---|---|---|
| `GEMINI_API_KEY` | Secret | At least 1 LLM key | Google AI Studio → Get API key |
| `OPENROUTER_API_KEY` | Secret | Recommended | openrouter.ai → Keys (`:free` models) |
| `GROQ_API_KEY` | Secret | Recommended | console.groq.com → API Keys |
| `YOUTUBE_CLIENT_ID` | Secret | Yes (for upload) | Printed by `auth_youtube.py` |
| `YOUTUBE_CLIENT_SECRET` | Secret | Yes (for upload) | Printed by `auth_youtube.py` |
| `YOUTUBE_REFRESH_TOKEN` | Secret | Yes (for upload) | Printed by `auth_youtube.py` (keep OAuth app *In production*) |
| `YOUTUBE_API_KEY` | Secret | Optional | Google Cloud Console (`search.list` 100/day separate bucket) |
| `PIXABAY_API_KEY` | Secret | Optional | pixabay.com/api/docs/ (100 req/60s) |
| `OPENALEX_API_KEY` | Secret | Optional | OpenAlex free key ($1/day CC0 budget vs $0.10/day keyless) |
| `NASA_API_KEY` | Secret | Optional | api.nasa.gov (1,000/hr vs 50/day `DEMO_KEY`) |
| `YOUTUBE_PRIVACY` | Variable | Optional | Default `unlisted`; switch to `public` after review |
| `RUN_MODE` | Variable | Optional | `auto`, `short`, `longform`, or `podcast_clip` |
| `GEMINI_MODELS` / `OPENROUTER_MODELS` / `GROQ_MODEL` | Variable | Optional | Swap model IDs anytime without editing code |

## YouTube API & Monetization Policy Notes (2026–2027)
- **Nov 2, 2026 YouTube API update:** Unverified API projects are no longer forced to `private`-only uploads; `videos.insert` has a separate 100 uploads/day bucket.
- **Nov 16, 2026 YouTube API update:** `paidProductPlacementDetails.hasPaidProductPlacement` no longer defaults to `false` — explicitly sent by `youtube_uploader.py`.
- **Feb 1, 2027 YPP thresholds:** New applicants on/after Feb 1, 2027 face higher thresholds (reported at 1,000 subscribers + 8,000 watch hours in 365 days OR 20M qualified Shorts views in 90 days), and Shorts Creator Pool payouts require 10M Shorts views / 90 days (long-form payouts stay active if Shorts dips).
- **India taxes & disclosure (general info, consult a CA for specifics):** Once in YPP, submit Form **W-8BEN** with PAN in AdSense to apply the India–US tax treaty (generally reducing withholding from up to 24% worldwide to ~15% on US-viewer earnings only). Creator earnings typically fall under ITR profession code `16021`. Keep AI voice disclosure (`containsSyntheticMedia`) accurate under India's IT Amendment Rules, 2026 (G.S.R. 120(E)).
- **Future optional upgrade after revenue starts:** Move off free dev/prototyping LLM tiers (like Groq's dev tier and Gemini free tier) to paid pay-as-you-go APIs once profitable.
- **Optional Hindi voices:** Kokoro supports `hf_alpha`, `hf_beta`, `hm_omega`, `hm_psi` (`"kokoro_lang": "hi"`), which also require `fonts-noto-core` and changing `DejaVu Sans` in `video_builder.py` to `Noto Sans Devanagari`.
