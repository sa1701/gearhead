"""Plain-English explanation of the audio verdict, written by the local Ollama model.

The rule-based result (diagnosis.py) stays the source of truth: the part, the confidence and
the evidence numbers are never taken from the model. The model only gets the verdict and the
click summary and writes a short explanation. If Ollama is off, slow, or answers with nothing,
this returns None and the caller keeps the rule-based text, with no error shown.

Only Ollama is used here (never the paid Claude provider), whatever GEARHEAD_PROVIDER says.
"""
from __future__ import annotations

import re

from .diagnosis import BASIS

EXPLAIN_TIMEOUT_S = 60.0
MAX_TOKENS = 220

SYSTEM = (
    "You explain a car sound check to a car owner in plain English. You are given a verdict that "
    "was already decided by a fixed rule set, plus numbers measured from the recording. Rules:\n"
    "- Do not change, question or replace the verdict, the part or the confidence number.\n"
    "- Use only the numbers given. Do not invent symptoms, causes, costs or repair steps.\n"
    "- Give numbers as they are. Never call a number or rate high, low, fast, slow or normal.\n"
    f"- Say that this is {BASIS}, and that a mechanic should check the car.\n"
    "- Write 2 to 4 short sentences, no lists, no headings."
)


def build_prompt(d: dict) -> str:
    f = d["features"]
    lines = [
        f"Verdict: {d['verdict']}",
        f"Confidence: {d['confidence']} out of 80 (a rule-of-thumb score, not a probability)",
        f"Clicks found: {f['clicks']} in {f['duration']:.1f} seconds",
        f"Click rate: {f['rate']:.1f} per second",
        f"Regularity: {round(f['regular'] * 100)}% of gaps close to the typical gap",
        f"Smoothness: {round(f['smooth'] * 100)}% of gaps change gradually",
    ]
    if d.get("alternatives"):
        lines.append("Also fits: " + ", ".join(a["verdict"] for a in d["alternatives"]))
    return "\n".join(lines) + "\n\nExplain this to the owner."


def _local_provider():
    from ..ai.ollama_provider import OllamaProvider
    return OllamaProvider(timeout=EXPLAIN_TIMEOUT_S)


_WORDS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
    "sixteen seventeen eighteen nineteen twenty".split())}
_NUM = re.compile(r"\b(\d+(?:\.\d+)?)\b|\b(" + "|".join(w for w in _WORDS if w != "zero") + r")\b", re.I)
# No rule in diagnosis.py defines "high", "fast" and so on, so any such claim is unbacked.
_VAGUE = re.compile(
    r"\b(very|extremely|highly|severe(ly)?|rapid(ly)?|fast|quick(ly)?|slow(ly)?|heavy|heavily|loud(ly)?|"
    r"intense(ly)?|(high|low|big|huge|large)\s+(click\s+)?(rate|count|number|frequency))\b", re.I)


def _measured(d: dict) -> list[tuple[float, float]]:
    """(value, tolerance) for every number the model was given."""
    f = d["features"]
    return [(f["clicks"], 0), (d["confidence"], 0), (80, 0), (f["duration"], 0.5), (f["rate"], 0.5),
            (round(f["regular"] * 100), 1), (round(f["smooth"] * 100), 1)]


def numbers_match(text: str, d: dict) -> bool:
    """True only if every number in the text equals a measured value (within rounding)."""
    allowed = _measured(d)
    for m in _NUM.finditer(text):
        n = float(m.group(1)) if m.group(1) else _WORDS[m.group(2).lower()]
        decimals = len(m.group(1).split(".")[1]) if m.group(1) and "." in m.group(1) else 0
        if not any(abs(n - v) <= (tol if not decimals else 0.05 + 1e-9) for v, tol in allowed):
            return False
    return True


def explanation(d: dict) -> str | None:
    """The model's wording for a diagnosis that named a part, or None to use the rule-based text."""
    if not d.get("sure"):
        return None
    try:
        text = _local_provider().complete(SYSTEM, [{"role": "user", "content": build_prompt(d)}],
                                          max_tokens=MAX_TOKENS)
    except Exception:       # Ollama off, timed out, or errored: quietly use the rule-based text
        return None
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    if not text or _VAGUE.search(text) or not numbers_match(text, d):
        return None     # empty, unbacked intensity claim, or a number the recording does not show
    if BASIS not in text.lower():
        text += f" This is {BASIS}."
    return text


def with_explanation(d: dict) -> dict:
    """The diagnosis plus an optional `explanation`. Every other field is returned untouched."""
    text = explanation(d)
    return {**d, "explanation": text} if text else d
