"""A plain-English summary of a confirmed repair, written by the local Ollama model.

The planner's log stays the source of truth. The model only sees that log and rewords it.
Its text is thrown away if it uses a number that is not in the log, and then the page shows
the log on its own. The number check cannot catch every wrong sentence.

When no cause was proven the model is not asked at all. In a trial it told the owner of a
car that was still broken that the cooling system was "functioning properly".
"""
from __future__ import annotations

import re

from . import intake
from .session import Result

MAX_TOKENS = 260

SYSTEM = (
    "You explain a finished car diagnosis to the owner in plain English. Everything was already decided. Rules:\n"
    "- Use only the facts given. Do not add symptoms, causes, costs, risks or advice.\n"
    "- Say which check gave the cause away and what it showed, then what was repaired and how it was confirmed.\n"
    "- Copy numbers exactly as given, and do not work out new ones.\n"
    "- Write 2 to 4 short sentences, no lists, no headings."
)
ENDING = "RESULT: fixed. The car was driven again after the last repair and the fault code did not come back."
_WORDS = {w: str(i) for i, w in enumerate(
    "two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen twenty".split(), start=2)}     # "one" is left out: "one of the wires"
_NUMBER = re.compile(r"\d+(?:\.\d+)?|\b(?:" + "|".join(_WORDS) + r")\b", re.I)


def _showed(step: dict) -> str:
    if isinstance(step["reading"], bool):
        return "yes, this is true" if step["reading"] else "NO, this is not true on this car"
    return "open circuit" if step["reading"] > 9000 else f"{step['reading']} {step['unit']}"


def build_prompt(result: Result) -> str:
    lines = []
    for step in result.log:
        if step["step"] == "check":
            lines.append(f"CHECK: {step['text']}. Showed: {_showed(step)}. {'Passed' if step['ok'] else 'FAILED'}.")
        elif step["step"] == "fix":
            after = "The fault code did not come back" if step["confirmed"] else "A fault code was still there"
            lines.append(f"CAUSE FOUND: {step['because']}. REPAIR: {step['text']}. {after} after driving.")
        else:
            lines.append(step["text"])
    return "\n".join(lines + [ENDING, "", "Explain this to the owner."])


def _numbers(text: str) -> set[float]:
    return {float(_WORDS.get(n.lower(), n)) for n in _NUMBER.findall(text)}


def explanation(result: Result) -> str | None:
    if result.status != "fixed":
        return None
    prompt = build_prompt(result)
    try:
        text = intake.local_model().complete(SYSTEM, [{"role": "user", "content": prompt}], max_tokens=MAX_TOKENS)
    except Exception:       # Ollama off, timed out, or errored: the log speaks for itself
        return None
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    return text if text and _numbers(text) <= _numbers(prompt) else None
