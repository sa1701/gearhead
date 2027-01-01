"""Feature check eval: does it stop questions about features the car lacks, and only those?

Short model calls only, no answers written. Every step is stored, so a rule can be
re-scored without running the model again. All the questions go through one prompt
before the next prompt starts: the model then keeps its instructions in memory, which
is faster and cooler than switching on every question.

Run:  python -m eval.feature_eval            # the check alone, on the sets used to build it
      python -m eval.feature_eval holdout    # the whole gate, before and after, on new questions
      python -m eval.feature_eval names      # the whole gate, with and without the part-name swap
      python -m eval.feature_eval --set=seen      # the gate as it is now, on every question above
      python -m eval.feature_eval --set=<name>    # the same, on gold/<name>-<car>.jsonl
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict

from src.ai import get_gate_provider, get_provider
from src.brain import diagnose, feature, subject
from src.brain.diagnose import _retrieve
from src.brain.feature import could_be_on_a_2000_car, name_feature, named_in_manual, parse_era
from src.brain.gate import covers, covers_before_feature_check
from src.library.wording import in_manual_words

from .gpu_guard import stay_cool
from .store import (CAR, GOLD_DIR, RESULTS_DIR, append_jsonl, load_gold, load_holdout,
                    load_passing_set, load_unanswerable_holdout, load_vague, load_vehicle_set,
                    pending, read_jsonl, read_results)

ONE_SHOT_CHUNKS = 6
OUT = RESULTS_DIR / "feature.jsonl"
OUT_HOLDOUT = RESULTS_DIR / "feature_holdout.jsonl"
OUT_NAMES = RESULTS_DIR / "names.jsonl"


def _named_parts(car: str) -> list[dict]:
    rows = json.loads((GOLD_DIR / f"feature-names-{car}.json").read_text(encoding="utf-8"))
    return [{"id": f"fn-{i:02d}", "question": r["question"]} for i, r in enumerate(rows, 1)]


def build_sets(car: str = CAR) -> list[dict]:
    """Every older question about this car. Questions about other vehicles are left out,
    because the other-vehicle check deals with them first."""
    groups = [
        ("no answer, second 30", False, load_unanswerable_holdout()),
        ("vague", True, load_vague(car)),
        ("everyday names", True, _named_parts(car)),
        ("older held-out, on this car", True,
         [r for r in load_holdout(car) if r["kind"] != "unanswerable"]),
        ("mentions another vehicle, on this car", True,
         [r for r in load_vehicle_set(car) + load_passing_set(car) + load_passing_set(car, True)
          if r["kind"] != "unanswerable"]),
        ("no answer, first 30", False, load_gold(car, answerable=False)),
        ("answerable", True, load_gold(car, answerable=True)),
    ]
    return [{"id": r["id"], "question": r["question"], "group": name, "should_pass": should_pass}
            for name, should_pass, rows in groups for r in rows]


def _summary(rows: list[dict], key: str) -> None:
    counts = defaultdict(lambda: [0, 0])
    for row in rows:
        counts[(row["group"], row["should_pass"])][0] += bool(row[key])
        counts[(row["group"], row["should_pass"])][1] += 1
    for (group, should_pass), (declined, total) in counts.items():
        print(f"  {key}: {declined} of {total} declined | {group} | should {'pass' if should_pass else 'be declined'}")


def run(limit: int | None = None, car: str = CAR, holdout: bool = False) -> None:
    out = OUT_HOLDOUT if holdout else OUT
    questions = read_jsonl(GOLD_DIR / f"features-{car}.jsonl") if holdout else build_sets(car)
    questions = questions[:limit]
    if not questions:
        raise SystemExit("No questions found.")
    brain = get_gate_provider(get_provider())

    names = out.with_suffix(".names.jsonl")
    for row in pending(questions, names):
        stay_cool()
        append_jsonl(names, {"id": row["id"], "feature": name_feature(row["question"], brain)})
    features = {r["id"]: r["feature"] for r in read_results(names)}
    print(f"{len(features)} features named", flush=True)

    for row in pending(questions, out):
        feature = features[row["id"]]
        in_manual = named_in_manual(feature, car) if feature else None
        reply = None
        if in_manual is False:
            stay_cool()
            reply = could_be_on_a_2000_car(feature, brain)
        record = {**row, "feature": feature, "in_manual": in_manual, "era_reply": reply,
                  "missing": reply is not None and parse_era(reply) == "no"}
        if holdout:
            hits, _ = _retrieve(row["question"], car, brain=None, final=ONE_SHOT_CHUNKS)
            record["declined_before"] = not covers_before_feature_check(row["question"], car, hits, brain)
            record["declined_after"] = record["declined_before"] or record["missing"]
        append_jsonl(out, record)
    rows = read_results(out)
    for key in (("declined_before", "declined_after") if holdout else ("missing",)):
        _summary(rows, key)


def _gate_result(question: str, sections: list[str], car: str, brain, swap: bool) -> dict:
    """Whether the whole gate declines, and whether a page from the right section was found."""
    for module in (diagnose, subject, feature):
        module.in_manual_words = in_manual_words if swap else (lambda text, car: text)
    hits, _ = _retrieve(question, car, brain=None, final=ONE_SHOT_CHUNKS)
    return {"declined": not covers(question, car, hits, brain),
            "right_section": any(hit["section"] in sections for hit in hits) if sections else None}


def run_names(car: str = CAR) -> None:
    """Questions that use everyday part names, through the same gate with the swap off and on."""
    questions = read_jsonl(GOLD_DIR / f"names-{car}.jsonl")
    if not questions:
        raise SystemExit("No questions found.")
    brain = get_gate_provider(get_provider())
    for row in pending(questions, OUT_NAMES):
        stay_cool()
        record = {**row, "searched_as": in_manual_words(row["question"], car)}
        for name, swap in (("before", False), ("after", True)):
            for key, value in _gate_result(row["question"], row["sections"], car, brain, swap).items():
                record[f"{key}_{name}"] = value
        append_jsonl(OUT_NAMES, record)
        print(f"  {row['id']}", flush=True)
    rows = read_results(OUT_NAMES)
    for name in ("before", "after"):
        _summary(rows, f"declined_{name}")
        named = [r for r in rows if r["sections"]]
        print(f"  right section found {name}: {sum(r[f'right_section_{name}'] for r in named)} of {len(named)}")


def run_gate(name: str, car: str = CAR) -> None:
    """The whole gate as it is now, on one question set. Keeps what the model said.

    It resumes by question id, so delete the results file before scoring a changed gate.
    """
    if name == "seen":
        questions = build_sets(car)
        for older in ("features", "names"):
            questions += [{**row, "id": f"{older}-{row['id']}", "group": f"{older}: {row['group']}"}
                          for row in read_jsonl(GOLD_DIR / f"{older}-{car}.jsonl")]
    else:
        questions = read_jsonl(GOLD_DIR / f"{name}-{car}.jsonl")
    if not questions:
        raise SystemExit("No questions found.")
    if any("should_pass" not in row for row in questions):
        raise SystemExit(f"The {name} set does not say what should pass. Use eval.gate_eval for it.")
    out = RESULTS_DIR / f"gate_{name}.jsonl"
    brain, said = get_gate_provider(get_provider()), []
    ask = brain.complete

    def keep(**kwargs) -> str:
        try:
            said.append(ask(**kwargs))
        except Exception as e:      # the gate lets a question through when the model fails, which is no score
            raise SystemExit(f"The model stopped answering, so the run stopped. Finished rows are saved. {e}") from e
        return said[-1]

    brain.complete = keep
    for row in pending(questions, out):
        stay_cool()
        said.clear()
        result = _gate_result(row["question"], row.get("sections") or [], car, brain, swap=True)
        append_jsonl(out, {**row, **result, "said": list(said)})
    rows = read_results(out)
    _summary(rows, "declined")
    for row in rows:
        if row["declined"] == row["should_pass"]:
            print(f"  wrong: {row['id']} {row['question']} {row['said']}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if "names" in sys.argv[1:]:
        sys.exit(run_names())
    names = [a.split("=")[1] for a in sys.argv[1:] if a.startswith("--set=")]
    if names:
        sys.exit(run_gate(names[0]))
    numbers = [a for a in sys.argv[1:] if a.isdigit()]
    run(limit=int(numbers[0]) if numbers else None, holdout="holdout" in sys.argv[1:])
