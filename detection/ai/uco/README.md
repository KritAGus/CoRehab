# Training with 27 real people (UCOPhyRehab++)

The team's PT session has two people. That is too few to know how much healthy people differ,
and the "virtual people" augmentation depends on exactly that number. This folder takes it
from 27 people in a public dataset instead.

Data: UCOPhyRehab++ (University of Córdoba), Zenodo
[10.5281/zenodo.17935737](https://doi.org/10.5281/zenodo.17935737), CC BY 4.0. Motion-capture
hip, knee and ankle positions of 27 people doing 8 lower-body exercises, with a 2 to 5 score
per repetition. The raw files (230 MB) are not in this repo. `reps/` holds what was derived
from them: 636 reps, cut and measured by the team's own tracker.

## What was done

1. `uco_export.py` picks the three exercises that match the team's (seated knee extension,
   straight leg raise, heel slide) and projects each recording onto the plane the leg moves
   in, so it reads like a side-view video. The projected knee angle is within 0.5° of the 3D
   angle on average (worst case 3.9°).
2. `uco_reps.mjs` runs those tracks through `engine.js` and `exercises.js`, the same code the
   app uses, and writes `reps/*_reps.csv` and `reps/*_curves.csv` in the format of
   `detection/reference/`. 160 recordings gave 206 + 217 + 213 reps from 27 people.
3. `uco.py` measures how much the 27 people differ (`person_spread.json`).
4. `../train_ai_grader.py` uses that spread for the virtual people of all 10 exercises.

| How much people differ (sd of a person's median, log scale) | Team's 2 people | UCO's 27 people |
|---|---|---|
| Tempo (rep time, rise time, hold) | 0.167 | 0.415 |
| Range of movement | 0.086 | 0.148 |

So real people differ about 2.5 times more in tempo, and 1.7 times more in range, than the
team's two people suggested. Posture spread still comes from the team's two people, because
UCO has no trunk markers.

## Result (`compare.py`, 4 random seeds, `comparison.json`)

For the UCO tests the people are split in 3 groups. Each group is graded by a model whose
spread was measured on the other two groups only, so those people are new to it.

| Test on real reps | v2.1 (2-person spread) | Retrained (27-person spread) |
|---|---|---|
| Team's approved reps graded 5, by a model that never saw them | 134 to 136 of 136 | 135 of 136 |
| The PT's 4 wrong reps marked down | 3 of 4 | 3 of 4 |
| Team's other person graded 5 | 32 to 36 of 39 | 35 to 36 of 39 |
| **Unseen UCO people: good reps graded 5** | **431 to 468 of 534 (81 to 88%)** | **499 to 504 of 534 (93 to 94%)** |
| Unseen UCO people: reps with an injected error marked down | 506 to 521 of 534 (95 to 98%) | 488 to 513 of 534 (91 to 96%) |
| UCO reps that break one of the team's limits, marked down | 74 to 76 of 84 | 75 to 79 of 84 |

The gain is fewer false alarms on people the model has not seen: about 1 good rep in 7 was
marked down before, about 1 in 15 now. The cost is that it is a little more lenient: a few
more injected errors get through, and the three wrong reps it catches now get a 3 more often
than a 2.

A third configuration also fed the UCO reps in as good examples for the three matched
exercises. It did not help (506 to 511 of 534 on unseen UCO people, 33 of 39 on the team's
other person), so it is not used. The shipped model uses only the spread.

## What UCO could not give

- **Graded labels.** UCO scores every rep 2 to 5, but the files do not say who scored them or
  by what criteria, and almost all are 4 or 5. `score_test.py` tries to predict the score
  from the rep features, with people held out: correlation 0.28 to 0.33, and the right score
  for 115 to 137 of about 210 reps where always guessing the commonest score gets 103 to 114.
  That is too weak to train a regression on, so the grader is still good-versus-wrong.
- **Real wrong reps.** Nobody in UCO was asked to do an exercise wrongly. The wrong examples
  are still the team's limits broken on purpose.
- **A PT's judgement.** No PT approved the UCO reps against the team's protocol. This is why
  they set the spread and are not used as approved examples.

## Limits to keep in mind

- UCO is motion capture; the app uses a tablet camera. The reps were shifted onto the team's
  scale (centre from the team's approved reps, spread from UCO) before any test, using all UCO
  reps. So the UCO tests show whether the model copes with how people vary, not whether its
  absolute thresholds are right.
- The dataset files do not state the frame rate. 25 frames per second is assumed; with it the
  UCO and team rep times agree (heel slide 6.4 s vs 6.5 s, seated extension 4.1 s vs 4.1 s).
- UCO's leg raise is "as high as possible", which conflicts with the team's "too high" limit:
  57 of 217 UCO leg raises break it.
- Three exercises, all lying or seated. The spread is applied to the standing and side-lying
  exercises too, which is an assumption.

## Run it again

Download `dataset_3d_with_angles.json` and `ucophyrehab2_data.jsonl` from Zenodo into a folder, then from the repo root:

```
python3 detection/ai/uco/uco_export.py <folder> /tmp/uco_tracks.json
node detection/ai/uco/uco_reps.mjs . /tmp/uco_tracks.json detection/ai/uco/reps
python3 detection/ai/uco/compare.py && python3 detection/ai/uco/compare.py --uco-reps     # about 6 minutes
python3 detection/ai/uco/score_test.py
python3 detection/ai/train_ai_grader.py        # add --team-spread for the v2.1 model
cd detection && npm test
```

Cite: Aguilar-Ortega, Zafra-Palma, Muñoz-Salinas, Marín-Jiménez. UCOPhyRehab++: A multi-modal and multi-view dataset for human rehabilitation analysis. Scientific Data, 2026. doi:10.1038/s41597-026-07362-5. Data under CC BY 4.0.
