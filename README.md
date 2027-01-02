<!-- markdownlint-disable MD033 -->
<div align="center">

# 🚗 GEARHEAD

**A local-first AI assistant that diagnoses car problems and suggests the likely fix, grounded in real workshop manuals, with the diagram and the page it came from.**

Python · FastAPI · Retrieval-Augmented Generation · Multimodal LLM · Ollama · ChromaDB · PyMuPDF

[![tests](https://github.com/sa1701/gearhead/actions/workflows/tests.yml/badge.svg)](https://github.com/sa1701/gearhead/actions/workflows/tests.yml)

<img src="docs/showroom.jpg" alt="GEARHEAD start screen: a Nissan Patrol Y61 in 3D on a mirror floor at dusk, with a bar to describe the problem" width="820" />

</div>

---

## What it does

Tell GEARHEAD what's wrong — in plain words (*"my brakes shudder when I slow down"*) or as an OBD fault code — and it interviews you like a mechanic, one question at a time, then returns a **grounded, cited fix**: the steps, the real labelled diagram from the service manual, and the exact page it came from.

It runs locally. In Claude mode, the question, the manual excerpts and the diagram pages go to the language model. In **Ollama mode, your questions and manuals stay on your machine**, and it is free. The first run downloads the models it needs. After that it works offline. Error reports go to Sentry only if you set a key for it.

### Why it's built this way
- **Grounded, not guessed.** Answers are built from pages of the real manual and are told to cite them. If the manual does not seem to cover the question, GEARHEAD says so, because a wrong car repair is a safety risk. Neither works every time with a small local model: in a November 2026 test on 60 unseen questions, the best setup cited a correct page for 24 of the 30 it should answer, and answered 9 of the 30 it should have refused. The checks added since then have only been scored on their own. See [eval/README.md](eval/README.md).
- **Reads diagrams.** Manual pages are rendered to images and, in Claude mode, passed to a multimodal model that interprets labelled engineering diagrams (e.g. distinguishing a front vs. rear brake caliper schematic). Ollama mode still renders and shows the cited diagram pages — captioned from the manual's own metadata instead of vision.
- **Built for one car first.** It is set up for the Nissan Patrol (Y61). Adding a second car by dropping in its manual is the goal, and it is not proven yet.

---

## How it works

```
        You (browser, car-dashboard UI)
                     │
        ┌────────────▼─────────────┐
        │   FastAPI backend         │   runs the interview loop
        └─────┬───────────────┬─────┘
              │               │
   ┌──────────▼─────┐   ┌─────▼──────────────┐
   │  The Library   │   │   The Brain (LLM)   │
   │  Chroma vector │   │  reasons + reads    │
   │  DB of manuals │   │  diagrams (vision)  │
   └──────────▲─────┘   └─────────────────────┘
              │
        📂 /manuals  ← service-manual PDFs you drop in
```

**Pipeline**
1. **Ingest** — service-manual PDFs are parsed (PyMuPDF), chunked, embedded, and stored in a local Chroma vector database (22 Patrol manuals → ~2,450 indexed chunks).
2. **Retrieve** — a wide vector search over the manuals, then a small local cross-encoder re-reads the question against each candidate and puts the best pages first.
3. **Gate** — if no manual page is a good match, GEARHEAD says so and asks for more detail instead of guessing. A vague complaint gets a second look first: the model names the part it is about, and the question goes ahead if the manual covers that part. Questions about another vehicle, or about a feature this car does not have, are declined.
4. **Interview** — the model asks the smartest next question to narrow the diagnosis, looping until it's confident.
5. **Diagnose** — it returns a cited fix: steps + the rendered manual diagram + source page.

**Engineering highlights**
- **Swappable model interface** (`AIProvider`) — the underlying LLM is pluggable behind a clean interface: the cloud Claude API (vision + prompt caching) or a fully local Ollama model, switched with a single env var.
- **Prompt caching** across the system + retrieved-context block cuts repeated per-turn token cost by ~90%.
- **Measured, not assumed.** An evaluation harness (`eval/`) scores retrieval, citations and refusals on fixed question sets, and [eval/README.md](eval/README.md) records what failed as well as what worked:
  - **Finding the page.** The first pipeline put a correct page in the top 6 for 41% of questions. Searching wide and then reranking lifted that to 69%.
  - **Refusing what it should.** A held-out test showed the gate letting through questions about parts the car does not have, such as an electric parking brake. A feature check raised the share it declines from 19 of 30 to 28 of 30, on questions written by a model that had not seen the rule. That was before the name swap below, which has since let one such question through. On 100 newer blind questions, a close earlier version declined 33 of 40 missing features and wrongly refused 7 of 60 good questions.
  - **Known weak spot.** The gate turns away good questions when the owner uses an everyday name for a part. Swapping those names for the manual's own ("handbrake" becomes "parking brake") cut that from 17 of 36 to 10 of 36 on a blind set. Two of those seven passed by chance, not because of the swap.
- **Tested on every change.** GitHub runs the unit and web tests on each pull request. They need no manual, key or model. The full flow with a real manual and model is checked with `python test_web.py`.

---

## Fault finding on a simulated car

GEARHEAD can also work a fault through from start to finish. Open `/car`, or use the "Fault demo" link on the main page. A simulated Patrol has a hidden fault in its cooling system (codes 13 and 28) or its charge air sensor circuit (code 33). GEARHEAD reads the codes, picks the most useful check for the time it takes, makes the repair, then drives the car again to see if the fault is gone. If nothing it knows explains the fault, it says so and repairs nothing.

<img src="docs/fault-hunt.jpg" alt="The fault hunt: a see-through Patrol with its cooling fan glowing, a list of suspects with the fan motor at 95%, and the temperature before and after the repair" width="820" />

The page shows the hunt in 3D. The Patrol turns see-through and the camera moves to each part as it is checked. A board shows how likely each cause is after every reading, and a chart compares the same drive before and after the repair. The readings, odds and temperatures come from the simulator run. The engine bay is a simplified drawing, not the real layout.

On 200 simulated cars per group it fixed every car with one clear fault, 94% of cars with a fault that comes and goes, and 92% of cars with two faults at once. In 7% of the two-fault cars it said the car was fixed when it was not. A fault it was never taught still costs about four hours of checks before it gives up.

For comparison, swapping up to three likely parts in a fixed order, with a road test after each, fixed 52% of the cars with one clear fault and fitted about two wrong parts per car. GEARHEAD fitted none.

**These are simulator scores.** The simulator and the fault knowledge have the same author, and the check times are assumptions, so they do not show how it would do on a real car.

---

## Tech stack

| Layer | Tool |
|---|---|
| Backend / web | Python, FastAPI |
| Retrieval | ChromaDB (local vector store) |
| PDF + image extraction | PyMuPDF |
| Reasoning + vision | Claude API (vision) **or** local Ollama (offline, free) behind a pluggable `AIProvider` |
| Frontend | HTML / CSS / vanilla JS with three.js: the selected car in 3D, a backdrop per car, and a camera that moves to the part being discussed |

---

## Project status

**Working end-to-end:** manual ingestion + search, grounded cited diagnosis, the interview loop, diagram rendering, fault finding on a simulated car, a FastAPI web app with a 3D showroom front end — and a **fully offline Ollama mode** (no API key, no cost).

**Next:** prove "add a car = drop a PDF" with a second vehicle.

---

## Running it locally

**Quickest look, with no manual, API key or AI model:** do steps 1, 2 and 5 below, then open `http://127.0.0.1:8000/car`. Hide a fault in the simulated Patrol and watch GEARHEAD find it.

```bash
# 1. create + activate a virtual environment
python -m venv .venv
.venv\Scripts\activate          # Windows  (use source .venv/bin/activate on macOS/Linux)

# 2. install dependencies
pip install -r requirements.txt

# 3. add your model API key to a local .env file (see .env.example)
#    — or skip the key entirely and use Ollama mode (below)

# 4. put the service-manual PDFs in manuals/nissan-patrol-y61, then build the search index
python ingest_manuals.py

# 5. launch the app
python run_app.py               # → http://127.0.0.1:8000
```

### Running it 100% free & offline (Ollama)

No API key, no cloud, no cost — the brain runs on your own machine:

```bash
ollama pull qwen2.5:7b-instruct   # once (any 7–8B instruct model works)
```

Then in your `.env`:

```ini
GEARHEAD_PROVIDER=ollama
GEARHEAD_OLLAMA_MODEL=qwen2.5:7b-instruct
```

For better answers, also pull `qwen3:8b`, set it as `GEARHEAD_OLLAMA_MODEL` and set `GEARHEAD_OLLAMA_GATE_MODEL=qwen2.5:7b-instruct`. In that November test the pair cited the correct page for 24 of 30 answerable questions, against 14 of 30 for qwen2.5 alone. It also answered slightly more of the questions it should have refused (9 of 30 against 7), and it is slower and uses more memory.

With no `ANTHROPIC_API_KEY` set, GEARHEAD picks Ollama automatically. The UI's engine badge shows which brain is under the hood. It was built on a laptop with an 8 GB GPU, which gets hot on long runs.

To run the tests: `pip install -r requirements-dev.txt`, then `pytest`.

**BLUEPRINT.md** has the original design notes and early build log.

---

## Project layout

```
gearhead/
├── BLUEPRINT.md          # design + build log
├── requirements.txt
├── ingest_manuals.py     # build the manual search index
├── run_app.py            # launch the web app
├── eval/                 # question sets, scoring code and results write-up
├── tests/                # run with pytest
├── manuals/              # service-manual PDFs (git-ignored — see note below)
└── src/
    ├── config.py         # keys + paths
    ├── ai/               # swappable AIProvider interface + implementations
    ├── library/          # manual ingestion, search, image rendering
    ├── brain/            # diagnosis, interview and the coverage gate
    ├── car/              # simulated car, fault knowledge and the check planner
    ├── sound/            # rule-based guess from the timing of clicks in a recording
    └── web/              # FastAPI server + 3D showroom UI (static/showroom.js, static/cars/cars.json)
```

---

## Credits

- **3D engine:** [three.js](https://threejs.org) r170, MIT licence. A copy is kept in `src/web/static/vendor/three` so the app runs offline.
- **3D car model:** "Nissan Patrol (Y61) 5door 2004" by Nieve5677 on [Sketchfab](https://skfb.ly/pvJSp), listed as Creative Commons Attribution 4.0. The model file is not in this repository. To see the car, download it yourself and save it as `src/web/static/cars/nissan-patrol-y61.glb`. Without it the app draws a plain stand-in.
- **Fonts:** Outfit and Inter, SIL Open Font License. Copies are kept in `src/web/static/fonts`.
- **Reranker:** ms-marco-MiniLM-L-12-v2, run through flashrank.

## ⚠️ Disclaimer & legal note

GEARHEAD is a personal/educational project. Its output is **not a substitute for a qualified mechanic** — every diagnosis carries a *"always verify with a professional"* warning, and the system is designed to refuse to guess when the manuals don't cover a problem.

Service manuals are copyrighted. **No manuals are included in this repository** — the `manuals/` directory and `.env` are git-ignored. Users supply their own PDFs locally for personal use.
