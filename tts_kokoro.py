import re
from pathlib import Path
import numpy as np
import soundfile as sf
from faster_whisper import WhisperModel
from kokoro_onnx import Kokoro

_WHISPER_CACHE: dict[str, WhisperModel] = {}


def _split_long_sentence(sentence: str, max_words: int) -> list[str]:
    words = sentence.split()
    if len(words) <= max_words:
        return [sentence]
    parts = []
    for i in range(0, len(words), max_words):
        parts.append(" ".join(words[i : i + max_words]))
    return parts


def _chunk_text(text: str, max_words: int = 40) -> list[str]:
    raw_sentences = re.split(r"(?<=[.!?।॥])\s+", text.strip())
    units = []
    for sent in raw_sentences:
        sent = sent.strip()
        if sent:
            units.extend(_split_long_sentence(sent, max_words))

    chunks, current = [], []
    for unit in units:
        words = unit.split()
        if current and len(current) + len(words) > max_words:
            chunks.append(" ".join(current))
            current = words
        else:
            current.extend(words)
    if current:
        chunks.append(" ".join(current))
    return chunks


def _resample_to_16k(samples: np.ndarray, src_sr: int) -> np.ndarray:
    arr = np.asarray(samples, dtype=np.float32).reshape(-1)
    if src_sr == 16000 or len(arr) == 0:
        return arr
    target_len = max(int(round(len(arr) * 16000.0 / float(src_sr))), 1)
    x_old = np.linspace(0.0, 1.0, num=len(arr), endpoint=False)
    x_new = np.linspace(0.0, 1.0, num=target_len, endpoint=False)
    return np.interp(x_new, x_old, arr).astype(np.float32)


def get_whisper_model(model_name: str = "base") -> WhisperModel:
    if model_name not in _WHISPER_CACHE:
        _WHISPER_CACHE[model_name] = WhisperModel(model_name, device="cpu", compute_type="int8")
    return _WHISPER_CACHE[model_name]


def _align_chunk_words(chunks: list[str], chunk_spans: list[tuple[float, float]]) -> list[dict]:
    """Maps ground-truth script tokens across exact Kokoro chunk audio durations (weighted by length)."""
    words = []
    for chunk, (t_start, t_end) in zip(chunks, chunk_spans):
        tokens = [tok for tok in chunk.split() if tok.strip()]
        if not tokens:
            continue
        dur = max(t_end - t_start, 0.2)
        weights = [max(len(tok), 2) for tok in tokens]
        total_w = float(sum(weights))
        cur = t_start
        for tok, w in zip(tokens, weights):
            span = dur * (w / total_w)
            words.append({"text": tok, "start": cur, "end": cur + span})
            cur += span
    return words


def synthesize_and_align(
    text: str,
    wav_path: Path,
    model_path: str = "models/kokoro-v1.0.onnx",
    voices_path: str = "models/voices-v1.0.bin",
    voice: str = "af_heart",
    lang: str = "en-us",
    speed: float = 1.02,
    whisper_model: str = "base",
) -> list[dict]:
    if not Path(model_path).exists() or not Path(voices_path).exists():
        raise FileNotFoundError(
            f"Kokoro model files missing ({model_path} / {voices_path}). "
            "Download kokoro-v1.0.onnx and voices-v1.0.bin from the kokoro-onnx "
            "model-files-v1.1 GitHub release into models/."
        )

    is_hindi = str(lang).strip().lower().startswith("hi")
    kokoro = Kokoro(model_path, voices_path)
    chunks = _chunk_text(text, max_words=18 if is_hindi else 40)
    if not chunks:
        raise ValueError("Narration text is empty.")

    audio_parts = []
    chunk_spans: list[tuple[float, float]] = []
    sr = 24000
    cursor = 0.0
    pause_sec = 0.18
    for idx, chunk in enumerate(chunks):
        print(f"[KOKORO] Chunk {idx + 1}/{len(chunks)} ({len(chunk.split())} words)")
        samples, sr = kokoro.create(chunk, voice=voice, speed=speed, lang=lang)
        arr = np.asarray(samples, dtype=np.float32).reshape(-1)
        chunk_dur = len(arr) / float(sr)
        chunk_spans.append((cursor, cursor + chunk_dur))
        audio_parts.append(arr)
        cursor += chunk_dur
        if idx < len(chunks) - 1:
            audio_parts.append(np.zeros(int(sr * pause_sec), dtype=np.float32))
            cursor += pause_sec

    full_audio = np.concatenate(audio_parts)
    total_dur = max(len(full_audio) / float(sr), 0.5)
    sf.write(str(wav_path), full_audio, sr, subtype="PCM_16")

    if is_hindi:
        # Whisper base transcribes Hindi audio in Urdu script; keep exact Devanagari words aligned to Kokoro chunk durations.
        return _align_chunk_words(chunks, chunk_spans)

    words = []
    try:
        model = get_whisper_model(whisper_model)
        audio_16k = _resample_to_16k(full_audio, sr)
        segments, _ = model.transcribe(audio_16k, word_timestamps=True, vad_filter=False)
        for seg in segments:
            if seg.words:
                for w in seg.words:
                    txt = w.word.strip()
                    if txt:
                        words.append({"text": txt, "start": float(w.start), "end": float(w.end)})
    except Exception as e:
        print(f"[ALIGN] faster-whisper failed, using even-spacing fallback: {e}")

    if not words:
        return _align_chunk_words(chunks, chunk_spans)
    return words
