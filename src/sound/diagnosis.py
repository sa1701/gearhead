"""A transparent, rule-based guess from click timing alone.

THIS IS A HEURISTIC, NOT A TRAINED MODEL. It only looks at when the clicks happen: how many,
how fast, and how regular. It cannot hear tone, whine, knock or grind, and it knows nothing
about the car's speed or steering. So it can only ever say "repeating clicks fit these parts",
and it says "not sure" when the clicks are too few or too irregular.

The score is a rule-of-thumb number from 0 to 80, not a measured probability.
Every rule is written out below so the result can be explained line by line.
"""
from __future__ import annotations

import statistics

BASIS = "based solely on the recording"
CAVEAT = ("This is a rule-based guess from the timing of clicks, not a trained model. "
          "It cannot hear tone or knock, and a mechanic should check the car.")
MAX_SCORE = 80          # no click pattern is strong enough to justify more than this
SURE_AT = 35            # below this score the answer is "not sure"
MIN_CLICKS = 5


def features(clicks: list[float], strength: list[float], duration: float) -> dict:
    """Numbers that describe the click pattern. All of them are shown to the user."""
    n = len(clicks)
    f: dict = {"clicks": n, "duration": duration}
    if n < 2:
        return {**f, "rate": 0.0, "regular": 0.0, "smooth": 0.0, "spread": None, "median_gap": None}
    gaps = [b - a for a, b in zip(clicks, clicks[1:])]
    med = statistics.median(gaps)
    if med <= 0:      # clicks at the same instant: no usable rhythm
        return {**f, "rate": 0.0, "regular": 0.0, "smooth": 0.0, "spread": None, "median_gap": None}
    # share of gaps within 30% of the typical gap: how metronome-like the clicking is
    regular = sum(abs(g - med) <= 0.3 * med for g in gaps) / len(gaps)
    # share of neighbouring gaps that differ by under 25%: a wheel speeding up or slowing down
    # changes the gap gradually, whereas a random knock jumps around
    pairs = list(zip(gaps, gaps[1:]))
    smooth = sum(abs(b / a - 1) <= 0.25 for a, b in pairs) / len(pairs) if pairs else 0.0
    spread = statistics.pstdev(gaps) / (sum(gaps) / len(gaps))
    span = (clicks[-1] - clicks[0]) + med
    return {**f, "rate": round(n / span, 2), "regular": round(regular, 2), "smooth": round(smooth, 2),
            "spread": round(spread, 2), "median_gap": round(med, 3),
            "punch": round(statistics.median(strength), 1) if strength else None}


def diagnose(clicks: list[float], strength: list[float], duration: float, silent: bool = False) -> dict:
    """The verdict object the UI shows. Always honest about what it is."""
    f = features(clicks, strength, duration)
    n = f["clicks"]
    base = {"basis": BASIS, "caveat": CAVEAT, "heuristic": True, "features": f}

    if silent:
        return {**base, "sure": False, "headline": "Not sure", "verdict": "Nothing to hear",
                "part_id": None, "confidence": None,
                "reasons": ["The recording is silent or almost silent."], "alternatives": []}
    if n < MIN_CLICKS:
        found = "no clicks" if n == 0 else f"only {n} click{'s' if n != 1 else ''}"
        return {**base, "sure": False, "headline": "Not sure", "verdict": "No repeating click found",
                "part_id": None, "confidence": None,
                "reasons": [f"Found {found} in {duration:.1f} s. At least {MIN_CLICKS} are needed to see a pattern.",
                            "Try a recording with the fault sound clearly audible, such as turning at low speed."],
                "alternatives": []}

    count = min(1.0, (n - 2) / 14)                     # more clicks, more evidence (full at 16)
    rate_ok = 1.0 if 2 <= f["rate"] <= 20 else 0.3     # wheel-speed clicking is a few to ~20 per second
    rhythm = 0.5 * f["regular"] + 0.5 * f["smooth"]
    steady = f["spread"] is not None and f["spread"] < 0.08   # a metronome is more engine-like than wheel-like

    cands = []
    cv = MAX_SCORE * count * rate_ok * rhythm * (0.75 if steady else 1.0)
    cands.append(("Worn outer CV joint", "cv-joint", cv,
                  [f"{n} clicks at about {f['rate']:.1f} per second.",
                   f"{round(f['regular'] * 100)}% of the gaps are close to the typical gap, "
                   f"and {round(f['smooth'] * 100)}% change gradually, like a wheel changing speed.",
                   "A worn outer CV joint typically clicks in time with wheel speed, most on turns."
                   + (" The gaps are almost perfectly even, which also fits an engine tick, so the score is lowered." if steady else "")]))
    tick = MAX_SCORE * 0.75 * count * f["regular"] * (1.0 if steady and 4 <= f["rate"] <= 25 else 0.0)
    cands.append(("Engine valve or injector tick", None, tick,
                  [f"{n} clicks at a very even {f['rate']:.1f} per second, which fits something turning at a fixed speed."]))
    loose = MAX_SCORE * 0.5 * count * (1 - f["regular"]) * (1 - f["smooth"]) if f["smooth"] < 0.5 else 0.0
    cands.append(("A loose or knocking component", None, loose,
                  [f"{n} clicks with uneven gaps (only {round(f['regular'] * 100)}% close to the typical gap)."]))

    cands.sort(key=lambda c: -c[2])
    name, part_id, score, reasons = cands[0]
    runner = cands[1]
    close = runner[2] >= score - 10 and runner[2] > 0
    if close:
        score -= 10                                    # two readings fit: say so and be less sure
    score = int(round(max(0, min(MAX_SCORE, score))))
    alternatives = [{"verdict": c[0], "part_id": c[1], "score": int(round(c[2]))}
                    for c in cands[1:] if c[2] >= 15]
    if score < SURE_AT:
        return {**base, "sure": False, "headline": "Not sure", "verdict": "The clicks do not form a clear pattern",
                "part_id": None, "confidence": None,
                "reasons": [f"Found {n} clicks but their timing is neither regular nor smoothly changing "
                            f"(best rule scored {score}, needs {SURE_AT})."],
                "alternatives": alternatives}
    if close:
        reasons = reasons + [f"Close second: {runner[0]}. Both fit this recording."]
    return {**base, "sure": True, "headline": "Best guess", "verdict": name, "part_id": part_id,
            "confidence": score, "reasons": reasons, "alternatives": alternatives}
