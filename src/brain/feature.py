"""The feature check: is the owner asking about a part this car has, or a fancier cousin of one?

The page match cannot tell "electric parking brake" from "parking brake". The manual has
good pages on the second, so a question about the first scores well and used to be
answered with repair steps for a part that is not on the car.

Three steps, and the manual decides first:
1. The model copies out the part or feature in the owner's own words, qualifiers included.
2. Code looks for those words in the manual text. Found means the question goes ahead.
3. Only if they are missing, the model is asked whether a plain car built in 2000 could
   have that part. "Rev counter" could be, so the question goes ahead. "Electric parking
   brake" could not. Only a clear "no" declines the question.

The year fits the only manual loaded today. A much newer car would need its own year.

Missing words alone never decline a question: owners say "handbrake" and the manual does not.
If a call fails or a reply is unclear, the question goes ahead, as it did before this check.
"""
from __future__ import annotations

import logging
import re
import unicodedata
from functools import lru_cache

from ..ai.provider import AIProvider
from ..library.search import all_texts

log = logging.getLogger(__name__)

FEATURE_MAX_TOKENS = 40
ERA_MAX_TOKENS = 20
MAX_QUESTION_CHARS = 1000
MAX_FEATURE_CHARS = 60     # a part name is a few words; anything longer is not one

FEATURE_SYSTEM = """You read a car owner's question and copy out the ONE part or feature it is about.
Use the owner's own words. Keep every word that says what type it is (electric, heated, automatic, rear).
Leave out the fault, the car's name and words like "my" or "warning light".
If the owner only describes a symptom and names no part, use "".
Reply with ONLY a JSON object and nothing else: {"feature": "..."}

Examples:
Q: The electric tow bar will not swing out. How do I reset it?
{"feature": "electric tow bar"}
Q: fan belt squeals on a cold start
{"feature": "fan belt"}
Q: turn the key and nothing happens
{"feature": ""}
Q: The massaging seats stay on. Which relay is it?
{"feature": "massaging seats"}
Q: shakes at 90 on the highway
{"feature": ""}
Q: rear diff whines when I lift off
{"feature": "rear diff"}"""

ERA_SYSTEM = """You know car equipment history. Say whether a plain 4x4 or family car built in 2000 could have this part or feature.
Everyday, slang and regional names for ordinary parts count as "yes". So do electric windows, central locking, air conditioning, cruise control, ABS and airbags, which were common by 2000.
Modern electronics, driver aids, phone and screen features, and powered, heated or automatic versions of parts that were manual or plain in 2000 count as "no".
Reply with ONLY a JSON object.

Examples:
fan belt: {"in_2000": "yes"}
electric tow bar: {"in_2000": "no"}
gas pedal: {"in_2000": "yes"}
massaging seats: {"in_2000": "no"}
front shocks: {"in_2000": "yes"}
digital rear-view mirror: {"in_2000": "no"}"""

_FEATURE_FIELD = re.compile(r'"feature"\s*:\s*"([^"]*)"')
_ERA_FIELD = re.compile(r'"in_2000"\s*:\s*"(yes|no)"', re.IGNORECASE)


def parse_feature(reply: str) -> str:
    """The feature named in the reply, or "" if it names none."""
    found = _FEATURE_FIELD.search(reply)
    feature = found.group(1).strip() if found else ""
    return feature if len(feature) <= MAX_FEATURE_CHARS else ""


def parse_era(reply: str) -> str:
    """"yes" or "no" if the reply gives exactly one of them, else ""."""
    answers = {answer.lower() for answer in _ERA_FIELD.findall(reply)}
    return answers.pop() if len(answers) == 1 else ""


def _plain(text: str) -> str:
    """Lower-case words with simple plurals removed, so "heated seats" finds "Heated seat"."""
    text = unicodedata.normalize("NFKC", text)   # the PDFs store "fi" and "fl" as one character
    words = re.findall(r"[a-z0-9]+", text.lower())
    return " ".join(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
                    for w in words)


@lru_cache(maxsize=4)
def _manual_text(car: str) -> str:
    """Each chunk twice: as it is, and with words split over a line end ("cir- cuit") joined."""
    texts = all_texts(car)
    joined = [re.sub(r"(?<=[A-Za-z])-\s+(?=[a-z])", "", text) for text in texts]
    return " | ".join(f" {_plain(text)} " for text in texts + joined)


def words_in_manual(feature: str, car: str) -> bool:
    """True if the manual uses these words, in this order, next to each other."""
    phrase = _plain(feature)
    return bool(phrase) and f" {phrase} " in _manual_text(car)


def _ask(brain: AIProvider, system: str, content: str, max_tokens: int) -> str:
    return brain.complete(system=system, messages=[{"role": "user", "content": content}],
                          max_tokens=max_tokens, thinking=False)


def name_feature(problem: str, brain: AIProvider) -> str:
    """The feature in the owner's own words, or "" if they only describe a symptom."""
    return parse_feature(
        _ask(brain, FEATURE_SYSTEM, f"Q: {problem[:MAX_QUESTION_CHARS]}", FEATURE_MAX_TOKENS))


def could_be_on_a_2000_car(feature: str, brain: AIProvider) -> str:
    """The model's raw reply on whether a plain car of the manual's age could have it."""
    return _ask(brain, ERA_SYSTEM, feature, ERA_MAX_TOKENS)


def asks_about_missing_feature(problem: str, car: str, brain: AIProvider) -> bool:
    """True only if the question is clearly about a feature this car does not have."""
    try:
        feature = name_feature(problem, brain)
        if not feature or words_in_manual(feature, car):
            return False
        return parse_era(could_be_on_a_2000_car(feature, brain)) == "no"
    except Exception:
        log.exception("Feature check failed; the question goes ahead.")
        return False
