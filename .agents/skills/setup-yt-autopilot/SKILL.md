---
name: setup-yt-autopilot
description: Sets up, configures, verifies, and deploys the $0 commercial-safe yt-autopilot YouTube automation repository (Python env, FFmpeg, Kokoro-82M weights, dry-run rendering, YouTube OAuth token generation, and GitHub Actions setup). Use when bootstrapping or verifying this project on a user's machine.
---

# Setup yt-autopilot

Follow these steps sequentially. Do NOT request raw API keys in chat—instruct the user to fill `.env` or GitHub Secrets themselves.

## 1. Check Prerequisites
- Verify `python --version` (3.11+ required), `git --version`, and `ffmpeg -version`.
- On Windows, if missing, guide or run `winget install Python.Python.3.11 Git.Git Gyan.FFmpeg` (restart shell after install).
- On Linux/macOS, note `ffmpeg` (and `espeak-ng` if Kokoro needs it).

## 2. Create Virtual Environment & Install Packages
- Create `.venv`, activate it, and run `pip install -r requirements.txt`.
- Run `python -m py_compile *.py` to confirm zero syntax errors.

## 3. Download Kokoro-82M Apache-2.0 Weights
- Create `models/` if missing.
- Download from `https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/`:
  - `models/kokoro-v1.0.onnx` (~310 MB)
  - `models/voices-v1.0.bin` (~27 MB)
- Do NOT commit `models/` (already in `.gitignore`).

## 4. Prepare `.env` Safely
- Copy `.env.example` to `.env` if `.env` does not exist.
- Tell the user which free, cardless keys to paste into `.env` locally (at least 1 LLM key: `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, or `GROQ_API_KEY`; optional: `OPENALEX_API_KEY`, `NASA_API_KEY`, `PIXABAY_API_KEY`, `YOUTUBE_API_KEY`).
- Pause and wait for confirmation that they have added at least one LLM key before running Step 5.

## 5. Run Local Dry-Run Verification
- Run with `DRY_RUN=true` and `RUN_MODE=short` (`$env:DRY_RUN="true"; $env:RUN_MODE="short"; python main.py` on PowerShell).
- Verify `work/final_video.mp4` and `work/metadata_preview.json` exist and check duration/resolution via `ffprobe`.
- Optionally run `RUN_MODE=longform` with `DRY_RUN=true` to verify `work/thumbnail.jpg` (1280x720) and ~8.5–9.5 min output.

## 6. YouTube OAuth Setup (User-Driven Browser Step)
- Guide the user through Google Cloud Console (NO billing account needed):
  1. Create project, enable **YouTube Data API v3**.
  2. Configure OAuth consent screen (External), add scope `https://www.googleapis.com/auth/youtube.upload`, add their email under Test users, and click **Publish App** (In production) so refresh tokens do not expire after 7 days.
  3. Create **Desktop app** OAuth Client ID, download JSON as `client_secrets.json` in repo root.
  4. Remind them to verify their phone number once in YouTube Studio for custom thumbnails.
- Run `python auth_youtube.py` and instruct the user to copy the 3 printed values into `.env` and GitHub Secrets (do NOT echo/store secrets in committed files).

## 7. GitHub Actions Deployment
- Verify `git status` shows NO `.env`, `client_secrets.json`, `token.json`, `models/`, or `work/`.
- Help initialize Git and push to GitHub (public repo = unlimited standard Actions minutes; private repo = within GitHub Free ~2,000 standard minutes/month — 4 runs/week uses ~180–400 min/month).
- Provide the exact GitHub Secrets/Variables checklist from `ANTIGRAVITY_HANDOFF.md`.
- Trigger `workflow_dispatch` with `privacy: unlisted`, `run_mode: short` first and verify upload in YouTube Studio.

## Do NOT Trigger This Skill For
- Adding paid APIs, switching to `edge-tts`, or scraping copyrighted podcasts/Reddit (see `AGENTS.md`).
