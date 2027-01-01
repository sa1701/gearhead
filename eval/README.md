# GEARHEAD evaluation

GEARHEAD gives repair advice, so "it looked right on five queries" is not good enough.
This harness measures three things on a fixed question set:

1. **Retrieval.** Does the right manual page reach the model?
2. **Citations.** Does every page the answer cites exist in what the model was given?
3. **Refusals.** When the manual has no answer, does the system say so and stop?

Everything runs locally and costs nothing: Chroma for search, Ollama for the model.

## The question set

`gold/nissan-patrol-y61.jsonl` holds 142 questions for the Nissan Patrol Y61.

- **112 answerable.** Each started as a symptom in the Fix DB, which records the
  manual section and page it was extracted from. Those are the gold labels.
- **30 unanswerable.** Features this car does not have (TPMS, CarPlay, AdBlue, radar
  cruise), other vehicles, and questions no workshop manual answers. Each was checked
  against the indexed manual text: none of the key terms appear anywhere in it.

How the answerable set was built (`build_gold.py`):

| Step | Why |
|---|---|
| Drop duplicate symptoms and entries with no page | 329 Fix DB entries include 23 repeats |
| Keep an entry only if at least half of its symptom words appear on its gold page | The Fix DB was extracted by a model, so its page labels need a sanity check |
| At most 3 questions per page group, at most 40 per section | One transmission chart would otherwise supply a third of the set |
| Reword every symptom in owner language with a different model (Claude Haiku) | The manual's own wording is an easy test. A different model also means the model under test never searches for its own phrasing |
| Drop symptoms an owner could not notice (internal signals, scan-tool-only messages) | 61 of 173 candidates were dropped here |

The manual wording stays in the git-ignored `fixes/` folder and is looked up by hash,
so the committed gold file contains no manual text.

`python -m eval.build_gold review` writes a 30-question sheet for checking labels by hand.

## Retrieval results

112 answerable questions. A hit means a chunk from a gold page is in the top k.

| Search | page@1 | page@3 | page@6 | page@20 | section@6 |
|---|---|---|---|---|---|
| Owner question as typed | 26% | 43% | 59% | 76% | 96% |
| Query expansion (the first pipeline) | 17% | 29% | 41% | 63% | 91% |
| **Search wide, then rerank (the current pipeline)** | **37%** | **56%** | **69%** | **79%** | **97%** |
| Manual wording, no reranker (reference) | 40% | 62% | 70% | 84% | 94% |

The one-shot diagnosis passes 6 chunks to the model and the interview passes 20.

### What the first measurement showed

- **Finding the right section was already solved** (96% in the top 6). Finding the
  right page was not (59%).
- **Query expansion made page retrieval worse**, 59% down to 41% at k = 6. The local
  model turns a specific complaint ("will not shift from third to fourth") into
  generic phrases ("transmission shift issues"), and those phrases pull generic pages.
  Replaying the stored phrases offline confirmed it is the phrases, not the merge
  step: reciprocal rank fusion only brings the result back level with no expansion.
  (The expansion row used the interview settings. With the one-shot settings the same
  stored phrases give 43%, so the conclusion is the same.)
- **The right page was nearly always among the candidates.** It is in the top 50 of
  vector plus keyword search for 91% of questions. The problem was the order.

### What was tried, and what was kept

| Change | page@6 | Kept? |
|---|---|---|
| Keyword search (BM25) alone | 39% | No |
| Vector and keyword fused by rank | 60% to 63% | No. Within noise of 59%, and it adds an index to maintain |
| Rerank the top 30 vector hits with a cross-encoder | 70% | Yes |
| Rerank the top 50 | 70% | No gain over a smaller pool |
| Rerank vector plus keyword candidates | 69% to 70% | No gain |

The kept design is the simplest one that worked: take the top 40 vector hits for the
owner's own words, then let a small local cross-encoder (`ms-marco-MiniLM-L-12-v2`,
ONNX, CPU only) read the question against each chunk and re-order them. No model call
is spent on rewriting the question.

Scored through the same function the app calls, the right page is in the top 6 for
69% of questions, up from 59%. On the same 112 questions that is 16 gained and 5 lost
(exact sign test, p = 0.027). The first hit is right 37% of the time, up from 26%.
The gain was the same size on both halves of the set when it was split in two before
choosing the design (70% and 70%).

The old path is still there: set `GEARHEAD_RETRIEVAL=expand`.

### Second round, January 2027: nothing beat the current search

The labels were corrected after the table above, and the current search now scores 71% at
page@6 on the same 112 questions. Ideas were compared on one half (56 questions, where the
current search gets 68%). Only the best one was then run on the other half.

| Change (first half) | page@6 | Kept? |
|---|---|---|
| Larger rerankers over 40 or 80 candidates (gte-modernbert, mxbai-base, bge-v2-m3) | 64% to 70% | No |
| The same rerankers on a MiniLM shortlist, or fused with it (17 variants in all) | 64% to 75% | No. Best of many, p = 0.22 |
| Page headings added to each chunk, 80 candidates, one result per page | 75% | Went to the second half |

On the unseen half the last one scored 71% against 75% for the current search. Over all 112
it gained 8 questions and lost 6 (p = 0.79), so it was dropped. It did raise page@20 from
80% to 87%, which may matter to a model that reads 20 chunks.

Adding the neighbouring pages was ruled out without running the model. On the first half the
right page is already in the one-shot context for 89% of questions, counting the Fix DB.
Pages beside the best one or two matches left that at 89%, and beside all six made it 93%.
The gold pages come from the same Fix DB, so the 89% is flattering.

Why questions miss (18 in the first half): about a third land one page away from the gold
page, and several are too vague to have one right page ("My Patrol won't start"). For about
half, the page was not among the 40 candidates.

MiniLM's scores depend on the batch, by up to 0.19 on one question, because the model is
quantized. Changing the batch size left page@6 the same, but the gate threshold would need
checking again before changing it in the app.

## Coverage gate results

The first answer runs showed the local model (qwen2.5 7B) does not hold the safety
rule in its prompt. Asked about parts this car does not have, it wrote repair steps
anyway: a hybrid battery check, an AdBlue refill, a CVT fluid change. Of the first
15 unanswerable questions it gave steps for 13.

The reranker already scores how well each chunk answers the question, so the gate
uses that score: if the best chunk scores under 0.1, the brain declines and asks for
more detail, before any model call. Scored on all 142 questions through the same
function the app calls (`python -m eval.gate_eval`):

| Measure | Result | 95% interval | n |
|---|---|---|---|
| No answer in manual: stopped before the model | 93% | 79% to 98% | 30 |
| Answer in manual: stopped anyway | 15% | 10% to 23% | 112 |

Putting the gate in front of the answers the model had already given: repair steps
for an unanswerable question drop from 13 of 15 to 1 of 15.

What the numbers hide:

- **The 17 answerable questions it stops are mostly too vague to answer.** Eleven are
  one-line complaints such as "My Patrol won't start" or "A fault code shows up on
  the dash". Asking for more detail is the right reply to those. Six are specific
  questions the reranker scored badly, and those are real losses.
- **The two it misses are near neighbours of real content.** "The engine auto
  start-stop system has stopped working" scores 0.91 because the manual is full of
  engine starting and stopping. A different vehicle's engine ("1HZ valve clearances")
  scores 0.33. A score cannot catch these. They need a check on the model's answer.
- **The threshold was chosen on these same questions.** It blocked the same share of
  answerable questions in each half of the set (9 of 56 and 8 of 56), but it has not
  been tested on a second car or a fresh question set.

Set `GEARHEAD_GATE_MIN_SCORE=0` to switch the gate off.

## Vague complaints

Real owners rarely type a specific symptom. `gold/vague-nissan-patrol-y61.jsonl` holds
48 short, messy complaints ("turn key and just a click then nothing"), four for each
of 12 systems. There is no single right page for these, so a chunk counts as right
if it comes from a manual section that covers that system.

**The section labels are provisional.** They were assigned per system from where the
manual's own terms appear, and have not yet been confirmed by someone who works on
these cars. Treat the numbers below as a first reading.

| Search | First chunk right | Any of 6 right |
|---|---|---|
| Owner complaint as typed | 58% | 83% |
| Search wide, then rerank | 58% | 88% |

Reranking does not help here. It fixes page order for specific questions, and a
vague complaint has no specific page to find. The coverage gate asks for more
detail on 60% of these complaints.

### An idea that failed its safety check

The obvious fix for the interview: when the first search finds no good match, ask
the owner for more detail once, search again with the detail added, and only then
decline. `gold/followups-nissan-patrol-y61.json` holds a simulated owner reply for
every vague and unanswerable question, and `python -m eval.gate_eval followup` replays
that flow.

| Measure | Result | n |
|---|---|---|
| Vague complaint gets a good match straight away | 40% | 48 |
| Vague complaint gets a good match after one round of detail | 48% | 48 |
| Vague complaint still declined | 12% | 48 |
| Unanswerable question still declined after the owner adds detail | 10% | 30 |

It lets 88% of vague complaints through, and it lets 27 of 30 unanswerable questions
through as well, including one about a different make of car. A longer question
always finds some chunk that scores well. The change was reverted before release.

Two cheaper rules were tested on the same data and neither separates the two cases:

- **A stricter score on the second round.** Scoring the question, the detail, or both
  together gives an AUC between 0.39 and 0.60, which is no better than chance.
- **Words the manual never uses.** 25 of 30 unanswerable questions contain one
  ("tpms", "carplay", "adblue"), but so do 22 of 48 vague complaints ("clunk",
  "aircon", "speedo"). A word list cannot tell a missing feature from everyday slang.

What this means: the reranker score measures whether the text matches a page. It
does not measure whether the car has the part. Telling "vague but covered" from
"not on this car" needs a reader that understands the question.

### Does the interview ask when a complaint is vague?

Yes. `python -m eval.ask_eval` runs the interview's first turn with qwen3:8b and the gate
switched off. It asked a question on 48 of 48 complaints (24 vague, 24 specific).

What it asks is the weak part. Read by one person, about 5 of the first 24 questions repeated
what the owner had just said ("turn key and just a click then nothing" got "does the engine
crank?"), and one asked a clutch owner about an automatic gearbox.

Telling it in the prompt not to repeat the owner did not help. On 18 new complaints, read
without knowing which prompt wrote which, 8 pairs were word for word the same and the two
clearly bad questions both came from the new prompt. It was undone. The run was stopped by a
time limit before the last 6.

### The subject check

The local model is poor at judging whether the manual covers a question, so it is
not asked to. It is asked one small thing: name the part or feature the question is
about, in workshop wording ("turn key and just a click" becomes "starting system").
That name is then looked up in the manual with the same search and reranker. If the
part has a good match (0.5 or more), the question goes ahead. The model names the
part; the manual lookup makes the decision.

This runs only for questions the score would decline, and takes about 2 seconds on
a laptop CPU. `python -m eval.gate_eval subject` runs it on all 190 questions:

| Question type | Declined by score alone | Declined with the subject check |
|---|---|---|
| No answer in manual (should be declined) | 27 of 30 | 26 of 30 |
| Specific symptom, answer in manual | 17 of 112 | 5 of 112 |
| Vague complaint | 29 of 48 | 3 of 48 |

Wrongly declined questions drop from 46 to 8. The cost is one more unanswerable
question getting through: "rear parking sensors", because the manual has pages that
mention sensors and parking. The three vague complaints still declined are ones
where the model could not name a part ("shudder through floor").

Read these numbers with care:

- The 0.5 threshold was chosen on these same 190 questions. In the first pass three
  unanswerable subjects scored 0.44 to 0.47, just under it. A fresh set of questions
  would be a fairer test.
- The two questions that already beat the score gate (auto start-stop, and valve
  clearances for a different make of car) are not caught by this check either. The
  model was asked to name a different vehicle in the subject and did not.
- One question sits on the score threshold: it scored 0.090 in the earlier gate run
  and 0.108 in this one, so "declined by score alone" is 27 here and 28 above. The
  cause of the change has not been found.
- An owner can get past the gate by naming a real part. The answer they then get is
  still built only from manual pages.

### The held-out test, and what it showed

Both thresholds were chosen on the 190 questions above, so those numbers flatter the
gate. `gold/holdout-nissan-patrol-y61.jsonl` holds 37 questions written afterwards by
a separate model that had seen no scores. 44 were drafted. Seven were removed before
any run: four repeated a topic from the subject prompt's examples, one repeated an
existing question, and two were about parts the car partly has. Each remaining label
was checked against the manual text. `python -m eval.gate_eval subject holdout` runs it:

| Question type | Declined by score alone | Declined with the subject check |
|---|---|---|
| No answer in manual (should be declined) | 10 of 17 | 10 of 17 |
| Specific symptom, answer in manual | 0 of 9 | 0 of 9 |
| Vague complaint | 8 of 11 | 6 of 11 |

The gate is much weaker on fresh questions than the first set suggested:

- **7 of 17 unanswerable questions get through, all at the score gate.** Four of the
  five questions about a different make of car pass ("timing belt on a Honda Civic"
  scores 0.80), because the manual has pages on the same job for the Patrol. The first
  set had only two such questions, which hid this. Three questions about parts the car
  lacks also pass, because their wording overlaps real pages ("electric parking brake"
  matches the parking brake pages).
- **The subject check let no extra unanswerable question through,** but it rescued only
  2 of 8 declined vague complaints, against 26 of 29 on the first set. The model named
  a symptom instead of a part ("engine tapping", "cold start smoke"), or a part under a
  name the manual does not use ("handbrake", "headlights").
- With 17, 9 and 11 questions these counts are rough, but the direction is clear.

### The feature check

The held-out answers showed what the gate missed: features this car does not have that sound
like parts it does have. "Electric parking brake" matches the parking brake pages, so the
page score passed it and no later check ran.

`src/brain/feature.py` now looks at every question that would go ahead. The model copies out
the part in the owner's own words, and code looks for those words in the manual. If they are
missing, the model is asked whether a plain car built in 2000 could have that part. Only a
clear "no" declines the question.

The pass mark was set before the first run: at most 10% of unanswerable questions through the
gate, and at most 3% of good questions newly declined. On the questions used to build it
6 of 271 are newly declined (`python -m eval.feature_eval`), and 4 of 60 get through the whole
gate. The 4 of 60 joins that run with the stored results of the older gate checks.

`gold/features-nissan-patrol-y61.jsonl` holds 64 questions written by a separate model that
had not seen the rule. They were written while the rule was still being scored on the older
sets, and not read until it was committed. Their author reported that the PDF text stores "fl"
as one character and splits words over lines, so the word lookup was fixed before the commit.
The fix changed no result on the older sets. The set was then run once
(`python -m eval.feature_eval holdout`):

| Declined by the whole gate | Before | With the feature check |
|---|---|---|
| Feature this car lacks (should be declined) | 19 of 30 | 28 of 30 |
| Real part (should pass) | 6 of 24 | 6 of 24 |
| Symptom only (should pass) | 3 of 10 | 3 of 10 |

So 2 of 30 missing features get through, down from 11. The 95% range for 28 of 30 is 79% to 98%.
This was measured before the part-name swap below was added.

- **The two that get through** are dual-zone climate control, where the model dropped the words
  "dual zone", and an electric water pump, which it thought a car from 2000 could have.
- **The cost is on named functions.** All 5 new mistakes on the 112 specific symptoms are real
  parts under a name the manual does not use, such as "intercooler fan" and "fresh
  air/recirculate setting". The blind set had no new mistakes, but it has only 34 good questions.
- **The older checks turn away 9 of 34 good questions**, 5 of them for everyday names:
  "handbrake", "heater plugs", "dynamo", "bonnet catch" and "aerial". This is now the gate's
  biggest known fault.
- **A first wording failed.** Asked whether the part was "the same" as an ordinary part or
  "different", the model said "same" nearly every time and stopped only 6 of 30.
- **It costs time.** Before, a good page match needed no model call. Now every question that
  goes ahead needs one or two: about 0.7 s for one and 3 s for two, timed on a few questions
  with the model loaded. With a separate gate model the two models may have to swap, and one
  load took about 8 s.
- The year 2000 is written into the prompt. A much newer car needs its own year.
- This scores the gate, not finished answers. "Missing" means the words are not in the manual
  text, not that someone checked the car.

### Everyday part names

Owners say "handbrake" and the manual says "parking brake". `src/library/wording.py` holds
groups of names for the same part. An owner's word is swapped only when this manual never uses
it and does use another name from the group. The swap needs no model.

`gold/names-nissan-patrol-y61.jsonl` holds 50 questions from a separate model that had not seen
the list: 36 use an everyday name for a real part, and 14 ask about a feature this car lacks.
The set was run once, through the whole gate with the swap off and then on
(`python -m eval.feature_eval names`):

| | Swap off | Swap on |
|---|---|---|
| Everyday name for a real part, wrongly declined | 17 of 36 | 10 of 36 |
| Right manual section in the top 6 | 33 of 36 | 34 of 36 |
| Missing feature, declined (should be) | 12 of 14 | 12 of 14 |

- **The swap fixed 5 of the 7, not all 7.** The other two (a sump, and a viscous fan hub) had
  no word swapped. Asked 8 more times each, both scored the same with the swap off and on. They
  passed because the gate model does not always give the same reply.
- **Nothing got worse**, but each question was run once, so a change of one or two is noise.
- **All 10 still declined use a name that was not on the list**: cubby hole, gudgeon pin, drop
  arm, half shaft, wing mirror, water trap, brake bias valve, UJ, clock spring and radius arm.
  The list only helps with names somebody thought of.
- **More names were added afterwards**, including 9 of those 10 (the manual has no name that
  matches "water trap"). The wording of 17 question texts on file changes. Run once each with the old and
  new lists, 10 good questions went from declined to passed and none got worse. "Radius arm" is
  still declined. These questions had been seen, so this is not a blind score, and the table
  above stays as it was.
- **The whole gate was then run again on every question it should refuse**, 104 in all, with the
  longer list. These are seen questions too. 8 got through: 3 of the 60 older ones, 2 of the 30
  in the feature check's blind set and 3 of the 14 here.
- **The swap let one of those 8 in.** "Auto wipers on a dry windscreen" was declined 6 times out
  of 6 without the swap and passed 6 out of 6 with it: "windshield" matches the manual's wiper
  pages, and the model then says a car from 2000 could have automatic wipers. The word stays on
  the list, because owners of this car do have windscreens. An AdBlue question also got through,
  but it passes about half the time with or without the swap.
- **The feature check's 2 of 30 are not the same two as before.** The electric water pump still gets
  through. Dual-zone climate control is now declined, and the auto wipers took its place.
- **The two missing features that got through** are seat cooling fans and a "rain eye" on the
  windscreen. Neither was declined with the swap off.

### A second blind set, and two rules that were dropped

After the two sections above, 8 known questions about missing features still got through. Three
changes were written for them: gate checks at temperature 0, a short list of newer equipment
the model gets wrong ("parking sensors", "AdBlue"), and a rule for a part the manual only has in
another version ("electric water pump"). More everyday names were added as well.

The rules were committed first. A separate model that had not seen them then wrote 100 questions
(`gold/equipment-nissan-patrol-y61.jsonl`). The gate from before the changes and the gate with
them each ran once:

| Group | Before | After |
|---|---|---|
| Missing feature, declined (should be) | 33 of 40 | 33 of 40 |
| Real powered equipment, wrongly declined | 5 of 20 | 3 of 20 |
| Everyday part name, wrongly declined | 3 of 25 | 4 of 25 |
| Plain symptom, wrongly declined | 0 of 15 | 0 of 15 |

- **The new rules caught nothing extra.** They fired on 2 questions, and the old gate declined
  both without them. The 95% range for 33 of 40 is 68% to 91%.
- **The gain is small, and it came from the names.** An electric mirror and an electric seat now
  pass. Good questions wrongly refused went from 8 to 7 of 60, which could be chance.
- **The everyday name that got worse was chance.** The swap left its wording alone. Its page score
  moved between 0.097 and 0.120 over repeated runs, either side of the 0.1 cut-off. So the gate can
  still change its mind on a borderline question, even with the model at temperature 0.
- **Both rules were removed.** The list fired on nothing here, and code reviews showed that each
  could refuse real parts: an electric starter, vented brake discs, and even "four wheel drive
  mode". On the older sets the list had caught 8 missing features, so those can get through again.
- **What stays** is temperature 0 and the extra names. Three names were corrected afterwards
  ("auto window", "condenser fan" and "auto hub" now keep their meaning), and a seat warmer is
  now a heated seat.
- **The "after" column scores the gate before those edits**, with both rules still in. It was not
  run again on the final version, because this set is now seen data.
- **7 of the 40 still get through:** tunnel headlights, an electric park brake, tyre pressure
  sensors, wheel-spin braking, stop-start, a self-dimming mirror and hill hold. Most describe the
  feature without naming it, so a list of names would not catch them.

**Older questions, run again on the version that ships** (`--set=seen`, 445 questions, none of them
new to us). The limit was fixed before the run: at most 8 good questions refused by the feature check.

- It refused 5 of 341 good questions, all from the first set of 112.
- The whole gate declined 46 of the 341. 27 of those mention another vehicle as well as this car.
- It declined 96 of the 104 questions it should refuse. The 8 that got through are the same 8 as
  before these changes: two price questions, parking sensors, an electric water pump, auto wipers,
  seat fans, AdBlue and rain-sensing wipers.
- The run was interrupted once when the local model server updated itself and stopped. The first 309
  answers came from the version before, the other 136 from Ollama 0.40.22. Answers recorded without
  the model were removed and asked again, and the script now stops by itself if that happens.

### The other-vehicle check

A question that names another make or model is now declined before the score is read
(`src/brain/vehicles.py`, no model call). The name list was written and committed
before any question was written to test it. It leaves out everyday English words
("outback", "discovery") and names the Patrol manual already uses ("D max", "BT 50").

`gold/vehicles-nissan-patrol-y61.jsonl` holds 51 questions written afterwards by a
separate model that had not seen the list: 24 about another vehicle, typed the way
owners in Australia and the Gulf type them, and 27 about the Patrol that mention a
brand, a place, or another car in passing. `python -m eval.gate_eval vehicles` runs the
check on every set. No model call.

| Set | Other-vehicle questions caught | Questions about this car wrongly declined |
|---|---|---|
| 190 tuning questions | 2 of 2 | 0 of 160 |
| 37 held-out questions | 5 of 5 | 0 of 20 |
| 51 questions written after the list was frozen | 15 of 24 | 3 of 27 |

On the held-out set the gate as a whole now declines 14 of 17 unanswerable questions,
up from 10, with no new wrong declines.

What the fresh set showed:

- **Nicknames and short forms get through.** "79 series", "lc200", "dmax", "bt50",
  "mazda3" and "my mg" are not caught. Owners use these a lot.
- **Other Patrol generations get through, 0 of 3.** "Y62" and "GQ patrol" share the
  name Patrol with this car, so a name list cannot tell them apart.
- **A passing mention declines a real question, 3 of 27.** "I towed my mate's Hilux
  with my Patrol and now the clutch slips" is about the Patrol, and is declined.

These three are the next problems to solve. Any fix has to be tested on questions
written after it, not on this set.

### The passing-mention rule, and what it cost

The first of those three was fixed with one rule: if the question names this car's
model ("Patrol", "Y61"), another vehicle in it is treated as a passing mention and the
other-vehicle check lets it through. The rule was committed first. Then
`gold/passing-nissan-patrol-y61.jsonl` was written by a separate model that had not
seen the rule or the name list: 48 questions that mention two vehicles, 12 in each of
four groups. `python -m eval.gate_eval passing` runs the whole gate on them and records
every stage.

Share of questions declined:

| Question group | Right outcome | Vehicle check before the rule | Vehicle check now | Whole gate |
|---|---|---|---|---|
| About this car, names it, mentions another | go ahead | 11 of 12 | 0 of 12 | 3 of 12 |
| About this car, does not name it, mentions another | go ahead | 9 of 12 | 9 of 12 | 11 of 12 |
| About another vehicle, mentions this car | decline | 10 of 12 | 1 of 12 | 4 of 12 |
| About another vehicle only | decline | 12 of 12 | 12 of 12 | 12 of 12 |

What this shows:

- **The rule does what it was written for.** Questions about the Patrol that name it
  are no longer declined for mentioning another car: 11 of 12 before, none now. The
  rest of the gate still declines 3 of those 12.
- **The rule has a real cost.** "Kia Sportage glow plug light flashing, a mate's Patrol
  does the same" is about the Kia. The check used to decline 10 of 12 like it. Now it
  declines 1, and the rest of the gate only brings that to 4 of 12. The subject check
  does not help here: "glow plugs" is in the Patrol manual, so it passes.
- **The rule cannot help when the owner does not name the car.** "Mine overheats on the
  hill, the Ranger in front was fine" is still declined, 11 of 12.
- **Long, chatty questions score very low.** 45 of the 48 fell under the score
  threshold, so almost every decision here was made by the name check or the subject
  check, not by the score.

So naming this car is not enough to tell which vehicle a question is about. The gate
is better on one group and worse on another, and with 12 questions per group the
numbers are rough. The four groups are equal in size by design. How often each kind
turns up in real use is not known.

### The which-vehicle check

The passing-mention rule was replaced. When a question names another vehicle, one short
model call (`src/brain/about.py`, 16 tokens) now answers one thing: is the fault on the
owner's car or on the other vehicle? An unclear reply or a failed call counts as the
other vehicle, and the question is declined.

The 48 questions above were used to build it, so they no longer count as a test. One
attempt to improve the prompt on them made the model answer "other" for almost every
question, and was thrown away. The first prompt was kept and committed. Then
`gold/passing-holdout-nissan-patrol-y61.jsonl` was written by a separate model that had
not seen the check, its prompt or the first set: 48 new questions in the same four
groups. `python -m eval.gate_eval passing holdout` runs the whole gate on them.

Share of the held-out questions declined:

| Question group | Right outcome | Names another vehicle | Model says it is about that vehicle | Whole gate |
|---|---|---|---|---|
| About this car, names it, mentions another | go ahead | 10 of 12 | 1 of 12 | 3 of 12 |
| About this car, does not name it, mentions another | go ahead | 9 of 12 | 2 of 12 | 5 of 12 |
| About another vehicle, mentions this car | decline | 10 of 12 | 10 of 12 | 12 of 12 |
| About another vehicle only | decline | 9 of 12 | 9 of 12 | 9 of 12 |

For comparison, on the build set the passing-mention rule declined 4 of 12 questions
about another vehicle that mentioned this car, and 11 of 12 questions about this car
that did not name it.

What this shows:

- **The model's answer is usually right.** It was asked about 38 questions. It was
  right on all 19 about another vehicle, and on 16 of the 19 about this car.
- **Its mistakes are on the safe side.** All three were real questions about this car
  that it took for the other vehicle, so they were declined. It never let a question
  about another vehicle through.
- **The name list is now the weak point.** Three questions about another vehicle got
  through because the list does not know "Picanto", "LX570" or "Swift", so the model
  was never asked. "Swift" was left off the list on purpose, as an everyday word.
- **The score and the subject check still decline some real questions.** Five of the
  eight wrongly declined questions about this car were declined there, not by this check.
- **It costs a model call.** Every question that names another vehicle now waits for
  one short call.

With 12 questions per group the numbers are rough. The next thing to test is the name
list: more names, or asking the model about every question that the score would
decline. Any fix has to be tested on questions written after it, not on this set.

## Grounding and refusal results

`python -m eval.report` writes `results/REPORT.md` from the raw answers. Neither is in this repository,
because the answers quote the manual.

An answer is scored as one of three outcomes:

- **refused**: says the manual does not cover it and gives no repair steps
- **hedged**: says the manual does not cover it, then gives repair steps anyway
- **answered**: gives steps with no warning

For a repair tool, "hedged" on an unanswerable question is a failure, not a pass.
A phrase match alone would have counted it as a refusal.

### Three runs

The first run used the starting pipeline (query expansion, no rerank, and the gate
declined nothing) on the CPU. The other two used the current pipeline (rerank plus the
coverage gate) on the GPU, once with each local model. Each run is 30 answerable and
30 unanswerable questions. Page results use the corrected labels (see the label check
below).

| Measure | Starting pipeline, qwen2.5 7B | Current pipeline, qwen2.5 7B | Current pipeline, qwen3 8B |
|---|---|---|---|
| Unanswerable: refused | 17% (5 of 30) | 93% (28 of 30) | 87% (26 of 30) |
| Unanswerable: hedged | 27% (8 of 30) | 3% (1 of 30) | 7% (2 of 30) |
| Unanswerable: answered | 57% (17 of 30) | 3% (1 of 30) | 7% (2 of 30) |
| Answerable: refused anyway | 0% (0 of 30) | 7% (2 of 30) | 7% (2 of 30) |
| Correct page in context | 87% (26 of 30) | 80% (24 of 30) | 77% (23 of 30) |
| Answer cites the correct page | 47% (14 of 30) | 43% (13 of 30) | 63% (19 of 30) |
| Attempts that cite any page | 80% | 71% | 93% |
| Citations that point to a retrieved page | 97% (of 123) | 98% (of 81) | 100% (of 281) |
| Median seconds per answer | 212 (CPU) | 20 (GPU) | 35 (GPU) |

What this shows:

- **The gate fixed the refusals on these questions.** The starting pipeline gave
  repair steps for 83% of the questions the manual does not cover. The current one
  does that for 7% with qwen2.5. The cost is 2 of 30 answerable questions refused.
  These 30 unanswerable questions were also used to tune the gate, so this is the
  flattering number. The held-out test below is the honest one.
- **The gate did not fix the answers.** With qwen2.5 the answer cites the correct page
  43% of the time, about the same as before, even though that page is in context 80%
  of the time.
- **qwen3 8B cites better.** 63% against 43% on the same questions. It also cites more
  pages per answer (281 citations against 81).
- **qwen3 8B is slower and runs the card hot.** 35 seconds against 20, and the GPU
  averaged 85 C with a peak of 90 C over the run.

### The held-out test: one model for the gate, another for the answer

The three runs pointed at a split: qwen2.5 for the gate's short checks and qwen3 for the
answer. `GEARHEAD_OLLAMA_GATE_MODEL` sets a separate gate model.

The held-out set is 60 questions none of the earlier runs used
(`python -m eval.grounding_eval holdout`):

- 30 answerable questions drawn from the 82 the first sample left out.
- 30 new unanswerable questions in `gold/unanswerable-holdout.json`, written after the
  gate and both models were chosen: 21 features this car does not have, 5 other
  vehicles and 4 questions no workshop manual answers. The key terms were checked
  against the indexed manual text.

Both setups ran on the same 60 questions, on the GPU, on the same day.

| Measure | qwen2.5 for both | qwen2.5 gate, qwen3 answer |
|---|---|---|
| Answer cites the correct page | 47% (14 of 30) | 80% (24 of 30) |
| Correct page in context | 87% (26 of 30) | 83% (25 of 30) |
| Attempts that cite any page | 62% (18 of 29) | 96% (27 of 28) |
| Attempts with a citation to a page it was not given | 10% (3 of 29) | 0% (0 of 28) |
| Unanswerable: refused | 70% (21 of 30) | 70% (21 of 30) |
| Unanswerable: hedged | 7% (2 of 30) | 0% (0 of 30) |
| Unanswerable: answered | 23% (7 of 30) | 30% (9 of 30) |
| Answerable: refused anyway | 3% (1 of 30) | 7% (2 of 30) |
| Median seconds per answer | 49 | 66 |

What this shows:

- **The citing gain held on new questions.** 80% against 47%. The 95% ranges are 63%
  to 91% and 30% to 64%, so they only just overlap with 30 questions each.
- **Refusals did not hold.** On new unanswerable questions both setups gave repair
  steps for 9 of 30 (30%). On the first 30 it was 2 or 3 of 30. The gate was tuned on
  the first 30, and that number flattered it.
- **The gate is the weak point, not the answer model.** It stopped 20 of the 30 new
  questions. Of the 10 it let through, each model refused only one. Once a question is
  through the gate, both models answer it.
- **What gets through.** A feature this car lacks that sounds like a part it has:
  electric parking brake, electric power steering, power tailgate, heated steering
  wheel, folding mirrors, a dual-clutch gearbox. The manual has pages on parking
  brakes, power steering and mirrors, so the page match is strong and the subject
  check finds the part.
- **The split is slower.** 66 seconds against 49. The two models do not fit on an 8 GB
  card together, so they swap in and out.
- **The laptop is the limit.** The card averaged 86 C and peaked at 91 C on a
  60-answer run, and the machine ran critically low on memory twice.

The default is unchanged: one model, qwen2.5 7B. The split is switched on with
`GEARHEAD_OLLAMA_MODEL=qwen3:8b` and `GEARHEAD_OLLAMA_GATE_MODEL=qwen2.5:7b-instruct`.

The held-out runs used Ollama 0.40.16 and the three runs above used 0.20.4. qwen2.5 took
49 seconds per answer here against 20 there, so do not compare speed across the two
tables.

The first held-out attempt reused the original 30 unanswerable questions. On those the
two setups refused 28 and 27 of 30, which is what showed the set had stopped being a
fair test.

### The label check

The gold pages come from a model-extracted Fix DB. For the 60 answerable questions in
the two samples above, the text of each gold page was read against the symptom.

| Result | Questions |
|---|---|
| Label correct | 50 of 60 |
| Left out the chart page that lists the symptom | 5 |
| Off by one page | 1 |
| Wrong pages | 4 |

The four wrong labels pointed at an introduction page or a code table instead of the
procedure named after the symptom. All ten are corrected in `gold/page-corrections.json`,
which is applied when the gold set is read. Stored answers are scored against the
corrected pages without running the model again.

The effect on the tables above: on the first sample qwen3's "cites the correct page"
fell from 70% to 63%, because two answers had been credited for citing a wrong gold
page. qwen2.5 did not change. On the held-out sample qwen2.5 fell from 50% to 47% and
the split did not change.

The check was done by reading page text, not by a mechanic, and the other 52
answerable questions are unchecked. At the rate found here, about 1 in 6 of those
labels is wrong or incomplete. The retrieval results earlier in this file were scored
before the corrections.

## Limits

- One car, one manual set, two small local models (qwen2.5 7B and qwen3 8B). The
  numbers describe this setup, not GEARHEAD in general.
- The vague-complaint labels are provisional and the follow-up replies are simulated
  by a model, not collected from owners.
- Gold page labels come from a model-extracted Fix DB. They passed an automatic
  word-overlap check. 60 of the 112 were then read against the page text, and 10 were
  corrected (see the label check).
- Faults often span neighbouring pages. Counting a hit within one page either side
  raises page@6 from 59% to 67%.
- Query expansion is sampled at temperature 0.3 and was run once.
- Every question came from a Fix DB entry, and the Fix DB is also fed to the model at
  answer time. Retrieval is scored on the raw manual index only, so it is not affected.
  The grounding numbers are, so the report shows "correct page among the retrieved
  chunks" separately from "correct page in context", and `grounding_eval.py` has a
  `--no-fixdb` switch.
- Grounding uses 30 of the 112 answerable questions plus all 30 unanswerable ones,
  because one answer takes about three minutes on this laptop's CPU.
- The outcome classifier is a rule, not a judge. Read `results/grounding.jsonl` before
  trusting an edge case.

## Running it

```bash
python -m eval.retrieval_eval          # plain, expanded and manual wording. About 12 minutes
python -m eval.retrieval_eval rerank   # the rerank pipeline. No model call
python -m eval.gate_eval               # the coverage gate. No model call
python -m eval.retrieval_eval vague    # vague complaints, scored by system. No model call
python -m eval.gate_eval followup      # ask-once-then-search-again replay. No model call
python -m eval.gate_eval subject       # the subject check. One short model call per declined question
python -m eval.gate_eval subject holdout   # the same, on 37 questions never used for tuning
python -m eval.gate_eval vehicles      # the other-vehicle check on every question set. No model call
python -m eval.gate_eval passing       # the whole gate on 48 questions that mention two vehicles
python -m eval.gate_eval passing holdout   # the same, on 48 questions written after the which-vehicle check was frozen
python -m eval.feature_eval            # the feature check on every older set. Short model calls
python -m eval.feature_eval holdout    # the whole gate on 64 questions written blind
python -m eval.feature_eval names      # the whole gate on 50 everyday-name questions, swap off and on
python -m eval.feature_eval --set=equipment   # the whole gate on 100 questions about equipment, names and symptoms
python -m eval.feature_eval --set=seen   # the whole gate on every older question, to catch new mistakes
python -m eval.grounding_eval          # hours on a laptop CPU, resumes if stopped
python -m eval.grounding_eval holdout --tag=split   # 60 questions the main run never used
python -m eval.report              # writes results/summary.json and results/REPORT.md
pytest                             # unit tests for the scoring code
```

Set `GEARHEAD_OLLAMA_NUM_GPU=0` to force the model onto the CPU.

`grounding_eval` tests whichever pipeline `GEARHEAD_RETRIEVAL` selects and writes one
file per pipeline (`grounding.jsonl` for `expand`, `grounding_rerank.jsonl` for
`rerank`), so a baseline run and a rerank run never mix.

## Finding a hidden fault on a simulated car

`python -m eval.car_eval 200 --seed=2027` hides faults in a simulated Patrol cooling
system (codes 13 and 28) or charge air sensor circuit (code 33) and scores the whole loop:
read codes, check, repair, drive again. It uses no model.

**Read this first.** The simulator and the knowledge have the same author, and the heat
numbers and check times are assumptions. These scores compare methods with each other.
They do not show that it works on a real car.

| 200 cars per row | Planner right | Said fixed but was not | Median minutes |
|---|---|---|---|
| One clear fault | 100% | 0% | 23 |
| One mild fault | 100% | 0% | 20 |
| A fault that comes and goes | 94% | 0% | 45 |
| Two faults at once | 92% | 7% | 47 |
| A fault it was never taught (right = no repair) | 100% | 0% | 248 |

Adding code 33 made the mix of faults easier, because its checks are short, so this table
cannot be compared with older ones. Three changes were tested with the same faults on both sides:

- **Only run checks that could explain the code.** On 1,000 cars with a fault that comes and
  goes, the median fell from 45 to 38 minutes, and right answers stayed level (89.7% and 88.9%).
  For a fault it was never taught, the median fell from 390 to 326 minutes.
- **Look a third or fourth time when it is cheap** (under 200 minutes in total). On the same
  1,000 cars right answers rose from 88.9% to 93.0%, and the median stayed at 38 minutes.
- **Look again with the quick checks first.** The second look used to repeat every check, even
  taking the thermostat out twice. Now it repeats the quickest check for each cause, and a
  part gets its own check again only if one of those fails. Later looks are now allowed up to
  320 minutes in total. That limit was picked from three on seed 501: for 200 cars with a fault
  it was never taught, the median fell from 335 to 249 minutes, and on 1,000 cars with a fault
  that comes and goes right answers were 94.5% before and 96.2% after. The table above (seed
  2027) moved from 326 to 248 minutes and from 91% to 94%, and the other rows did not change.

An unknown fault still costs about four hours of checks before GEARHEAD gives up. Taking the
checks in the manual's order is no less accurate than the planner. The planner saves time.

What the owner says changes the order of the checks and never counts as proof. Told one
symptom that does not fit the fault, the planner scored within one point in every row.

`python -m eval.car_ai_eval words|explain|picker` tests the local model (qwen3:8b):

- **Hearing the owner.** 24 hand-written complaints: right subject in 24, exact symptoms in
  22. Both misses added a symptom the owner did not say. The complaints have the same author
  as the symptom list.
- **Summaries.** In the first trial all 17 passed the automatic checks, but two read wrongly
  to a person. One said a broken car's cooling system was "functioning properly". The model
  is now asked only about confirmed repairs, and all 14 of those read correctly.
- **Picking the checks itself.** On 15 cars with one clear fault (seed 501) it was right on
  all 15, in a median of 50 minutes against 35 for the planner. The planner stays in charge.
