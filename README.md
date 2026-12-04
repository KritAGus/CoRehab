# CoRehab (Homestretch)

A home knee-rehab app that keeps patients and their physical therapist (PT) connected between visits.
CMU 24-679 Designing and Prototyping AI Systems, Project 2, Fall 2026.
Team: Lei Xiang, Pakin Kittithanyakorn, Krit Adireksarn, Kanticha Wongnongtaey, Shane Xiong.

**Try it:** https://kritagus.github.io/CoRehab/frontend/ (sample data; the camera, rep counting and AI grading work in the browser). For the full system, see [Run it](#run-it).

**Model:** [shanexf/homestretch-rep-grader](https://huggingface.co/shanexf/homestretch-rep-grader) · **Dataset:** [shanexf/homestretch-knee-rehab-reps](https://huggingface.co/datasets/shanexf/homestretch-knee-rehab-reps)

## What's here

| Folder | What it is |
|---|---|
| `frontend/` | Patient app (`patient.html`) and PT app (`pt.html`), plain HTML. `*-live.js` connect them to the backend. |
| `backend/` | Python server (`test_server.py`), app logic (`clinic.py`, `rehab_node.py`), general-knee rules (`knee_rules.py`), SQLite database. |
| `detection/` | Camera detection: PT reference recordings, tools, tests, and the AI rep grader (`detection/ai/`). The browser code is in `frontend/detection/`. |
| `docs/API.md` | Every screen and the endpoint behind it. |
| `knee-tracker-v1/` | The team's first prototype: a phone knee-angle tracker and knee-ROM agent skills (from `shanexf1/Rehabinated`). |

## Where AI is used

| Part | What it does | Where |
|---|---|---|
| Pose tracking | MediaPipe Pose tracks 33 body points live in the browser; video never leaves the device. | `frontend/detection-live.js` |
| Rep grading | A trained model grades each rep 1-5 (gradient-boosted trees plus a one-class good-rep model). It is trained on our own recordings, 14 clips of 2 team members with 140 reps labelled by a PT, plus augmented data whose person-to-person spread comes from 27 people in UCOPhyRehab++. Rules still count reps and give the live cues. `?grader=rules` switches back to the rule grade. | `frontend/detection/ai-grade.js`, `detection/ai/` |
| Weekly plan (knee replacement) | An LLM drafts next week's plan from the week's pain, camera form scores, feelings and notes. Code checks every draft, and the PT approves each change. | `backend/rehab_node.py` |
| Weekly plan (general knee) | Rules set every dose within the PT's limits; the LLM only ranks which new exercise to add. | `backend/knee_rules.py` |

The LLM needs `OPENAI_API_KEY` in `backend/.env` (see `.env.example`). Without it, the app uses the rule-based drafts and labels them "AI off".

## Run it

Needs Python 3.10+ (no other services). Node.js 18+ is only needed for the detection tests.

```
cd backend
pip install -r requirements.txt
python test_server.py            # then open http://localhost:8000
```

`DEMO_RESET=1` reloads the demo patients. `python llm_scenarios.py` tries the weekly plan draft on made-up weeks, and `--into <login>` puts one into the app's database.

## Tests

```
cd backend && python -m pytest tests       # backend and API
cd detection && npm test                   # detection and the AI grader
```

## How good is the AI rep grader

Read `detection/ai/README.md` before relying on it. On real reps the model grades 135 of 136 held-out approved reps a 5, marks down 3 of the 4 reps the PT marked wrong (never trained on), and grades 35 to 36 of 39 of a new person's good reps a 5. How much people differ in tempo and range comes from 27 people in the public UCOPhyRehab++ dataset (`detection/ai/uco/`): on those people, unseen by the model, 93 to 94% of good reps grade 5 (81 to 88% before). The synthetic wrong reps come from the team's own error limits, so for those errors the model mostly re-learns the rules. It is a course prototype, not a clinical score.

## Credits

App, backend, detection engine and PT reference data: the CoRehab team. The AI rep grader was built in `shanexf1/Rehabinated` and `shanexf1/RehabAI`, and the knee tracker in `shanexf1/Rehabinated`. UCOPhyRehab++ (University of Córdoba, CC BY 4.0, doi:10.5281/zenodo.17935737). Parts of the code were written with Claude (Anthropic).
