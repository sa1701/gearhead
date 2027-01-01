"""Does the interview ask when a complaint is vague, and answer when it is specific?

Runs the first turn of the interview and stops once the reply shows which kind it is.
The coverage gate is skipped, so this measures the interview alone. Needs Ollama.

A specific question may still deserve a question back, so asking there is a cost to
watch, not always a mistake. Diagnosing a vague complaint straight away is the failure.

Run:  python -m eval.ask_eval [limit] [--half=0|1] [--tag=name]
"""
from __future__ import annotations

import sys
import time

from src.brain import interview
from src.brain.interview import DiagnosisSession

from .gpu_guard import stay_cool
from .store import CAR, RESULTS_DIR, append_jsonl, load_gold, load_vague, pending, read_results

REPLY_TOKENS = 60       # enough to see QUESTION: or DIAGNOSIS: and read the question
CONTEXT_TOKENS = 8192   # 8 excerpts and the Fix DB block fit, and it saves memory


def questions(half: int, car: str = CAR) -> list[dict]:
    """24 vague and 24 specific per half, mixed so a run stopped early still covers both."""
    vague = [{**r, "kind": "vague"} for r in load_vague(car)][half::2]
    specific = [{**r, "kind": "specific"} for r in sorted(load_gold(car, answerable=True), key=lambda r: r["fix_hash"])]
    return [row for pair in zip(vague, specific[half::2]) for row in pair]


def run(limit: int | None, half: int, tag: str) -> None:
    out = RESULTS_DIR / f"ask_{tag}_{half}.jsonl"
    interview.covers = lambda *args, **kwargs: True
    for row in pending(questions(half), out)[:limit]:
        stay_cool()
        began = time.perf_counter()
        session = DiagnosisSession(row["question"])
        session.brain.num_ctx = CONTEXT_TOKENS
        reply = session.brain.complete(system=session.system, messages=session.messages, max_tokens=REPLY_TOKENS)
        append_jsonl(out, {"id": row["id"], "kind": row["kind"], "question": row["question"], "reply": reply,
                           "asked": interview._mode_and_body(reply)[0] == "question",
                           "context_tokens": session.brain.last_usage.input_tokens,
                           "seconds": round(time.perf_counter() - began, 1)})
    rows = read_results(out)
    for kind in ("vague", "specific"):
        got = [r for r in rows if r["kind"] == kind]
        print(f"{kind}: asked a question {sum(r['asked'] for r in got)} of {len(got)}")
    print(f"longest prompt {max(r['context_tokens'] for r in rows)} tokens, {sum(r['seconds'] for r in rows):.0f}s in all")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    options = dict(a[2:].split("=", 1) for a in sys.argv[1:] if a.startswith("--") and "=" in a)
    numbers = [int(a) for a in sys.argv[1:] if a.isdigit()]
    run(numbers[0] if numbers else None, int(options.get("half", 0)), options.get("tag", "now"))
