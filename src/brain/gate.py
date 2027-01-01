"""The coverage gate: do not let the model guess when the manual has no good match.

A small local model will write confident repair steps for a part this car does not
even have. The reranker already scores how well each chunk answers the question, so
a low best score means one of two things: the manual does not cover it, or the
question is too vague to match to a page. Either way the right move is the same:
say so and ask for more detail, before the model writes an answer.

On the eval set a threshold of 0.1 stops 28 of 30 unanswerable questions. It also
stops 17 of 112 answerable ones, most of them one-line complaints such as
"My Patrol won't start", which need more detail anyway.

A low score cannot tell a vague complaint about a part this car has from a question
about a part it does not have. So a question the score would decline gets a second
look (see subject.py): the model names the part, and the part is looked up in the manual.

A high score is not enough either: a feature this car lacks can match the pages of a part
it has. So a question that would go ahead gets a last check too (see feature.py).
"""
from __future__ import annotations

from ..ai.provider import AIProvider
from ..config import settings
from .about import is_about_another_vehicle
from .feature import asks_about_missing_feature
from .subject import name_subject, subject_is_in_manual
from .vehicles import other_vehicle_named

NOT_FOUND_MESSAGE = (
    "I could not match this to a page in the manual for this car, so I am not going to "
    "guess at a fix.\n\n"
    "Two things to check:\n"
    "- If the car has this part, describe what happens in more detail: what you see, "
    "hear or feel, when it happens, and any warning light that comes on.\n"
    "- If it is an accessory or a feature this model does not have, the factory manual "
    "will not cover it.\n\n"
    "⚠️ Always verify with a qualified professional before relying on this."
)


def manual_covers(hits: list[dict]) -> bool:
    """True if the best chunk is a good enough match to reason from.

    With no reranker scores (reranker unavailable, or the older expansion path) there
    is nothing to judge by, so the gate stays open.
    """
    if not hits:
        return False
    scores = [hit["rerank_score"] for hit in hits if "rerank_score" in hit]
    if not scores:
        return True
    return max(scores) >= settings.gate_min_score


def covers_before_feature_check(problem: str, car: str, hits: list[dict], brain: AIProvider) -> bool:
    """The page match and the other-vehicle check, without the feature check.

    A question about a different vehicle is declined first, however well it matches
    a page, because every manual has pages on the same common jobs. When a question
    names another vehicle, one short model call decides which vehicle it is about.
    Otherwise a good page match is enough. Without one, the question still goes ahead
    if the part it is about appears in the manual. That costs one short model call,
    and only for questions that would otherwise be declined.
    """
    if other_vehicle_named(problem, car) and is_about_another_vehicle(problem, car, brain):
        return False
    if manual_covers(hits):
        return True
    if not hits or settings.gate_subject_min_score <= 0:
        return False
    return subject_is_in_manual(name_subject(problem, brain), car)


def covers(problem: str, car: str, hits: list[dict], brain: AIProvider) -> bool:
    """True if the brain should go on to reason about this question.

    A good page match is not enough on its own: "electric parking brake" matches the
    parking brake pages. So a question that would go ahead gets one last check that the
    car has the feature it asks about (see feature.py).
    """
    return (covers_before_feature_check(problem, car, hits, brain)
            and not asks_about_missing_feature(problem, car, brain))
