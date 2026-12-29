import json
import os
import re
import time
import requests


def _split_csv(env_name: str, defaults: list[str]) -> list[str]:
    raw = os.getenv(env_name, "").strip()
    if not raw:
        return defaults
    return [item.strip() for item in raw.split(",") if item.strip()]


def _build_candidates() -> list[dict]:
    candidates = []

    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if gemini_key:
        gemini_models = _split_csv(
            "GEMINI_MODELS",
            ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-4-hydrogen"],
        )
        for model in gemini_models:
            candidates.append({
                "provider": "gemini",
                "model": model,
                "url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
                "headers": {
                    "Authorization": f"Bearer {gemini_key}",
                    "Content-Type": "application/json",
                },
            })

    openrouter_key = os.getenv("OPENROUTER_API_KEY", "").strip()
    if openrouter_key:
        openrouter_models = _split_csv(
            "OPENROUTER_MODELS",
            ["openrouter/free", "google/gemma-4-31b-it:free", "google/gemma-4-26b-a4b-it:free"],
        )
        for model in openrouter_models:
            candidates.append({
                "provider": "openrouter",
                "model": model,
                "url": "https://openrouter.ai/api/v1/chat/completions",
                "headers": {
                    "Authorization": f"Bearer {openrouter_key}",
                    "Content-Type": "application/json",
                    "HTTP-Referer": "https://github.com/yt-autopilot",
                    "X-Title": "YT Autopilot",
                },
            })

    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    groq_model = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip()
    if groq_key and groq_model:
        candidates.append({
            "provider": "groq",
            "model": groq_model,
            "url": "https://api.groq.com/openai/v1/chat/completions",
            "headers": {
                "Authorization": f"Bearer {groq_key}",
                "Content-Type": "application/json",
            },
        })

    if not candidates:
        raise RuntimeError(
            "No LLM API keys found. Set GEMINI_API_KEY, OPENROUTER_API_KEY, or GROQ_API_KEY."
        )
    return candidates


def _extract_json(text: str) -> dict:
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)

    try:
        parsed = json.loads(cleaned, strict=False)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        parsed = json.loads(cleaned[start : end + 1], strict=False)
        if isinstance(parsed, dict):
            return parsed

    raise ValueError(f"Could not parse JSON object from output: {cleaned[:240]}")


def ask_json(
    prompt: str,
    system_prompt: str = "Return ONLY a single valid JSON object. No markdown fences or extra text.",
    temperature: float = 0.7,
    timeout: int = 90,
) -> dict:
    candidates = _build_candidates()
    errors = []

    for idx, c in enumerate(candidates):
        payload = {
            "model": c["model"],
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt},
            ],
            "temperature": temperature,
        }
        try:
            print(f"[LLM] Trying {c['provider']} :: {c['model']}")
            resp = requests.post(c["url"], headers=c["headers"], json=payload, timeout=timeout)

            if resp.status_code == 429 or resp.status_code >= 500:
                msg = f"{c['provider']}:{c['model']} HTTP {resp.status_code}"
                print(f"[LLM] {msg} -> switching model")
                errors.append(msg)
                time.sleep(min(2 ** idx, 8))
                continue

            if resp.status_code >= 400:
                snippet = resp.text[:180].replace("\n", " ")
                msg = f"{c['provider']}:{c['model']} HTTP {resp.status_code} ({snippet})"
                print(f"[LLM] {msg} -> switching model")
                errors.append(msg)
                time.sleep(1.5)
                continue

            data = resp.json()
            raw_content = data["choices"][0]["message"]["content"]
            if isinstance(raw_content, list):
                raw_content = "".join(
                    part.get("text", "") for part in raw_content if isinstance(part, dict)
                )
            parsed = _extract_json(str(raw_content))
            print(f"[LLM] Success with {c['provider']} :: {c['model']}")
            return parsed

        except Exception as exc:
            msg = f"{c['provider']}:{c['model']} failed ({exc})"
            print(f"[LLM] {msg} -> switching model")
            errors.append(msg)
            time.sleep(1.5)

    raise RuntimeError("All configured LLM models failed:\n" + "\n".join(errors))
