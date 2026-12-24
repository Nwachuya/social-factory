"""Natural TTS speech helpers, exact number/currency/date word expansion & edge-tts synthesis."""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess
from pathlib import Path

DEFAULT_VOICE = "en-US-AvaMultilingualNeural"
FALLBACK_VOICE = "en-US-AndrewMultilingualNeural"
DEFAULT_VOICE_RATE = "-12%"
DEFAULT_VOICE_PITCH = "-2Hz"

_ONES = [
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
    "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
    "seventeen", "eighteen", "nineteen",
]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_MONTHS = [
    "", "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]
_ORDINALS = {
    1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth",
    6: "sixth", 7: "seventh", 8: "eighth", 9: "ninth", 10: "tenth",
    11: "eleventh", 12: "twelfth", 13: "thirteenth", 14: "fourteenth", 15: "fifteenth",
    16: "sixteenth", 17: "seventeenth", 18: "eighteenth", 19: "nineteenth", 20: "twentieth",
    21: "twenty-first", 22: "twenty-second", 23: "twenty-third", 24: "twenty-fourth",
    25: "twenty-fifth", 26: "twenty-sixth", 27: "twenty-seventh", 28: "twenty-eighth",
    29: "twenty-ninth", 30: "thirtieth", 31: "thirty-first",
}
_CURRENCY_WORDS = {
    "GBP": ("pound", "pounds"),
    "£": ("pound", "pounds"),
    "EUR": ("euro", "euros"),
    "€": ("euro", "euros"),
    "USD": ("U S dollar", "U S dollars"),
    "$": ("dollar", "dollars"),
    "CAD": ("Canadian dollar", "Canadian dollars"),
    "AUD": ("Australian dollar", "Australian dollars"),
    "CZK": ("Czech crown", "Czech crowns"),
}


def int_to_words(n: int) -> str:
    if n < 0:
        return f"minus {int_to_words(-n)}"
    if n < 20:
        return _ONES[n]
    if n < 100:
        t, rem = divmod(n, 10)
        return _TENS[t] if rem == 0 else f"{_TENS[t]}-{_ONES[rem]}"
    if n < 1_000:
        h, rem = divmod(n, 100)
        return f"{_ONES[h]} hundred" if rem == 0 else f"{_ONES[h]} hundred and {int_to_words(rem)}"
    if n < 1_000_000:
        th, rem = divmod(n, 1_000)
        return f"{int_to_words(th)} thousand" if rem == 0 else f"{int_to_words(th)} thousand {int_to_words(rem)}"
    if n < 1_000_000_000:
        m, rem = divmod(n, 1_000_000)
        return f"{int_to_words(m)} million" if rem == 0 else f"{int_to_words(m)} million {int_to_words(rem)}"
    b, rem = divmod(n, 1_000_000_000)
    return f"{int_to_words(b)} billion" if rem == 0 else f"{int_to_words(b)} billion {int_to_words(rem)}"


def year_to_words(year: int) -> str:
    if 2000 <= year <= 2009:
        return f"two thousand and {_ONES[year - 2000]}" if year > 2000 else "two thousand"
    if 2010 <= year <= 2099:
        return f"twenty {int_to_words(year - 2000)}"
    return int_to_words(year)


def amount_currency_to_words(amount: float, currency_code: str) -> str:
    """Expand an exact monetary amount into natural English words without rounding away hundreds (e.g. 15,500 -> fifteen thousand five hundred)."""
    code = (currency_code or "").strip().upper()
    singular, plural = _CURRENCY_WORDS.get(code, _CURRENCY_WORDS.get(currency_code, ("dollar", "dollars")))
    if amount >= 1_000_000 and int(round(amount)) % 100_000 == 0:
        millions = round(amount / 1_000_000, 1)
        whole = int(millions)
        frac = int(round((millions - whole) * 10))
        num_words = f"{int_to_words(whole)} million" if frac == 0 else f"{int_to_words(whole)} point {_ONES[frac]} million"
        return f"{num_words} {plural}"
    rounded = int(round(amount))
    unit = singular if rounded == 1 else plural
    return f"{int_to_words(rounded)} {unit}"


def iso_date_to_words(date_str: str) -> str:
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", (date_str or "").strip())
    if not m:
        return ""
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if not (1 <= mo <= 12 and 1 <= d <= 31):
        return ""
    return f"{_MONTHS[mo]} {_ORDINALS.get(d, int_to_words(d))}, {year_to_words(y)}"


def truncate_word_boundary(text: str, max_chars: int) -> str:
    """Truncate text cleanly on a word boundary (never mid-word, zero '...' ellipses, and zero dangling prepositions/conjunctions)."""
    s = re.sub(r"\s+", " ", (text or "").strip())
    if len(s) <= max_chars:
        return s
    cut = s[:max_chars].rsplit(" ", 1)[0].rstrip(" ,;:-·'\"")
    while cut:
        parts = cut.rsplit(" ", 1)
        if len(parts) == 2 and parts[1].lower() in ("of", "and", "the", "in", "at", "for", "to", "with", "on", "a", "an"):
            cut = parts[0].rstrip(" ,;:-·'\"")
        else:
            break
    return cut or s[:max_chars]


def normalize_for_speech(text: str, domain_pronunciations: dict[str, str] | None = None) -> str:
    """Apply domain pronunciations, preserve paragraph breath breaks (`\\n\\n`), and enforce clean punctuation spacing."""
    out = (text or "").replace("\r\n", "\n").replace("_", " ").replace("&amp;", " and ").replace("&", " and ")
    for raw_dom, spoken_dom in (domain_pronunciations or {}).items():
        if raw_dom and spoken_dom:
            out = re.sub(re.escape(raw_dom), spoken_dom, out, flags=re.IGNORECASE)
    # Expand abbreviations that neural TTS rushes or reads awkwardly
    out = re.sub(r"\bSt\.\s+", "Saint ", out)
    out = re.sub(r"\bThe PUB\b", "The Pub", out)
    out = re.sub(r"\bAI\b", "A I", out)
    out = re.sub(r"\bEU\b", "E U", out)
    out = re.sub(r"\bCAS\b", "Czech Academy of Sciences", out)
    # Ensure clean standard spacing after punctuation without inventing choppy period fragments
    out = re.sub(r":\s*", ", ", out)
    out = re.sub(r"([,;])(?=[A-Za-z0-9])", r"\1 ", out)
    out = re.sub(r"\.(?=[A-Z])", ". ", out)
    # Normalize spaces within paragraphs while preserving `\n\n` paragraph breath breaks
    paragraphs = [re.sub(r"[ \t]+", " ", p).strip() for p in re.split(r"\n\s*\n", out)]
    paragraphs = [re.sub(r"\s+([,.;?!])", r"\1", p) for p in paragraphs if p]
    return "\n\n".join(paragraphs)


def measure_audio_duration(audio_path: Path, fallback_words: int = 75) -> float:
    if shutil.which("ffprobe") and audio_path.exists():
        proc = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", str(audio_path)],
            capture_output=True,
            text=True,
        )
        if proc.returncode == 0:
            try:
                dur = float(json.loads(proc.stdout)["format"]["duration"])
                if dur > 1.0:
                    return dur
            except Exception:
                pass
    return max(18.0, round(fallback_words / 2.4, 1))


async def _synth_edge_tts(
    spoken_text: str,
    mp3_path: Path,
    voice: str,
    rate: str,
    pitch: str,
) -> tuple[list[dict[str, float | str]], list[dict[str, float | str]]]:
    import edge_tts

    last_err: Exception | None = None
    for attempt in range(1, 4):
        use_voice = FALLBACK_VOICE if (attempt == 3 and voice == DEFAULT_VOICE) else voice
        try:
            communicate = edge_tts.Communicate(spoken_text, use_voice, rate=rate, pitch=pitch, boundary="WordBoundary")
            word_events: list[dict[str, float | str]] = []
            sent_events: list[dict[str, float | str]] = []
            with mp3_path.open("wb") as out_f:
                async for chunk in communicate.stream():
                    ctype = chunk.get("type")
                    if ctype == "audio":
                        out_f.write(chunk["data"])
                    elif ctype == "WordBoundary":
                        word_events.append(
                            {
                                "offset_sec": float(chunk.get("offset", 0)) / 10_000_000.0,
                                "duration_sec": float(chunk.get("duration", 0)) / 10_000_000.0,
                                "text": str(chunk.get("text") or ""),
                            }
                        )
                    elif ctype == "SentenceBoundary":
                        sent_events.append(
                            {
                                "offset_sec": float(chunk.get("offset", 0)) / 10_000_000.0,
                                "duration_sec": float(chunk.get("duration", 0)) / 10_000_000.0,
                                "text": str(chunk.get("text") or ""),
                            }
                        )
            if mp3_path.exists() and mp3_path.stat().st_size > 1000:
                return word_events, sent_events
            raise RuntimeError("edge-tts emitted empty audio stream")
        except Exception as exc:
            last_err = exc
            if attempt < 3:
                await asyncio.sleep(1.5 * attempt)
    raise RuntimeError(f"edge-tts failed after 3 attempts: {last_err}")


def synthesize_voiceover(
    script_text: str,
    mp3_path: Path,
    *,
    domain_pronunciations: dict[str, str] | None = None,
    cta_hint_tokens: tuple[str, ...] = (),
    voice: str = DEFAULT_VOICE,
    rate: str = DEFAULT_VOICE_RATE,
    pitch: str = DEFAULT_VOICE_PITCH,
) -> dict[str, object]:
    """Synthesize ONE single-take MP3 and return duration, CTA start second, and word timings."""
    mp3_path.parent.mkdir(parents=True, exist_ok=True)
    spoken = normalize_for_speech(script_text, domain_pronunciations=domain_pronunciations)
    words, sentences = asyncio.run(_synth_edge_tts(spoken, mp3_path, voice, rate, pitch))
    duration = measure_audio_duration(mp3_path, fallback_words=len(spoken.split()))

    cta_start = max(duration - 6.0, 7.0)
    for idx in range(len(words) - 1, -1, -1):
        window_txt = " ".join(str(w.get("text") or "") for w in words[max(0, idx - 4) : idx + 2]).lower()
        if any(tok.lower() in window_txt for tok in cta_hint_tokens if tok):
            off = float(words[max(0, idx - 3)].get("offset_sec", 0.0))
            if off > 6.5:
                cta_start = off
                break

    return {
        "duration_sec": duration,
        "cta_start_sec": cta_start,
        "words": words,
        "sentences": sentences,
    }
