# AI rep grader

Grades every rep 1 to 5 with a model **trained on the PT-approved reps and augmented data**,
in place of the hand-written deduction rules (`frontend/detection/score.js`). Pose tracking and
rep counting are unchanged: MediaPipe Pose finds the joints, `engine.js` finds the reps, and
this model grades each rep.

## What the model is

Per exercise, two parts. The grade is the lower of the two.

1. **A classifier** (gradient-boosted trees): the probability that a rep is wrong.
   Below 0.5 is a 5, below 0.8 a 4, below 0.95 a 3, otherwise a 2.
2. **A one-class model of the good reps**: how far the rep is from all of them. It catches a
   rep that is unlike anything in training, and it names the reason shown to the patient.

Input for one rep: the movement curve (the main signal resampled to 101 points, reduced to its
shape) and the per-rep measures the tracker already computes (how far, how long, and the
exercise's form measures such as trunk lean or hip lift).

## The augmented training data

The session has 136 approved reps and 4 wrong ones, from two people. That is too little to
train on directly, so the training set is built from the approved reps:

**Virtual people (good examples).** Each approved rep is redone 15 times as another body
might do it: its own tempo, its own range, its own posture, and its own pacing (time warping,
magnitude warping and jitter on the curve). How much people differ in tempo and range is
measured on 27 people in the public UCOPhyRehab++ recordings ([`uco/README.md`](uco/README.md)):
tempo by a factor of about 1.5, range by about 16%. The team's two people had suggested 18%
and 9%. Posture spread still comes from the team's two people: about 1.5 times the spread
within one person. A virtual rep is redrawn until it breaks none of the team's error limits,
so it is still a good rep.

**Synthetic wrong reps (wrong examples).** A good rep with one error injected (two in a fifth
of them): one of the exercise's error limits broken by 10 to 80% (`limits.json`, exported from
`exercises.js`), a rushed rep (25 to 50% of the time), or far too little movement (30 to 55%).
An uneven or jerky curve is not treated as an error, because the PT approved several such reps.

**The 4 reps the PT marked wrong are never trained on.** They are only used to test.

| Exercise | Approved reps | People | Good examples | Wrong examples | What the classifier uses most |
|---|---|---|---|---|---|
| glute bridge | 12 | 1 | 192 | 192 | top_line, excursion, rise_s |
| heel slide | 18 | 2 | 288 | 288 | rise_s, hip_lift, knee_bend |
| mini squat | 11 | 1 | 176 | 176 | depth, trunk_lean, excursion |
| seated knee extension | 21 | 2 | 336 | 336 | short_of_straight, rise_s, lean_back |
| side lying abduction | 8 | 1 | 128 | 128 | excursion, lift, pelvis_roll |
| sit to stand | 11 | 1 | 176 | 176 | hands_on_thighs, trunk_lean_max, knee_at_stand |
| sitting knee bend | 12 | 1 | 192 | 192 | hip_forward, knee_bend, duration_s |
| standing knee bend | 10 | 1 | 160 | 160 | thigh_forward, trunk_lean, rise_s |
| step up | 21 | 1 | 336 | 336 | duration_s, body_rise, excursion |
| straight leg raise | 12 | 1 | 192 | 192 | trunk_move, knee_bend_top, excursion |

## Does augmentation help

Three tests, all on real reps: approved reps graded by a model that never saw them; the 4
wrong reps; and a new person (train on one person, grade the other person's approved reps,
with the posture spread learned from the other exercise only; tempo and range spread come
from the UCO people, who are in none of these tests).

| Training data | Held-out approved reps: grade 5 / 4 / 3 or less | Wrong reps marked down | New person's good reps graded 5 |
|---|---|---|---|
| No augmentation (one-class model only) | 127 / 7 / 2 | 2 of 4 | 22 of 39 |
| Synthetic wrong reps only | 107 / 15 / 14 | 3 of 4 | 19 of 39 |
| Virtual people only | 136 / 0 / 0 | 1 of 4 | 36 of 39 |
| **Both (the shipped model)** | 135 / 1 / 0 | 3 of 4 | 36 of 39 |

The augmentations are random. Over 4 random seeds the shipped configuration gives 135 of 136
approved reps a 5 every time, marks down 3 of the 4 wrong reps every time, and grades 35 to 36
of 39 of the new person's reps a 5. With the team's two-person spread (v2.1, run with
`--team-spread`) the same figures were 134 to 136, 3 of 4, and 30 to 36.

The 4 wrong reps with the shipped model:

| Rep | PT's label | Grade | P(wrong) |
|---|---|---|---|
| side lying abduction rep 2 | too high | 3 | 0.94 |
| side lying abduction rep 10 | too high | 5 | 0.26 |
| standing knee bend rep 11 | trunk leans | 3 | 0.93 |
| standing knee bend rep 12 | trunk leans | 3 | 0.93 |

New person, by direction (no augmentation, then both):

| Exercise | Trained on | No augmentation: graded 5 | Both: graded 5 |
|---|---|---|---|
| heel slide | P01 (8 reps) | 10 of 10 | 10 of 10 |
| heel slide | P02 (10 reps) | 0 of 8 | 5 of 8 |
| seated knee extension | P01 (10 reps) | 11 of 11 | 11 of 11 |
| seated knee extension | P02 (11 reps) | 1 of 10 | 10 of 10 |

## What this means

- **Virtual people are what fixed the new-person problem.** Without them a different body is
  marked down; with them most of the other person's good reps grade 5.
- **Synthetic wrong reps are what catch the errors, and they come from the team's own
  limits.** For those errors the classifier mostly re-learns the rules. It is not a second
  opinion on what a PT would call wrong.
- **Catching the trunk-lean reps is not independent evidence.** The 4-degree trunk-lean limit
  was set from those same two reps, and the synthetic wrong reps use that limit. The 45-degree
  "too high" limit was set before the session, so catching abduction rep 2 is a fair test.
- **Abduction rep 10 is missed.** It is half a degree over the limit, inside the 10% gap that
  keeps synthetic wrong reps apart from good ones.
- **The approved examples are still from two people.** Tempo and range spread now come from
  27 people, which roughly halved false alarms on people the model had not seen
  ([`uco/README.md`](uco/README.md)), and made the model a little more lenient: the wrong reps
  it catches get a 3 where v2.1 gave a 2. Posture spread still rests on two people. The curve
  augmentation strengths were chosen while looking at these results, which flatters them a
  little.
- **Not a clinical score.** A PT has to review the model before any patient use.

More people and PT-labelled wrong reps would replace both augmentations with real data.

## Files

| File | What it does |
|---|---|
| `detection/ai/export_limits.mjs` | Writes `limits.json`: the team's error limits per measure |
| `detection/ai/ai_model.py` | Features, the one-class model, and the augmentations |
| `detection/ai/train_ai_grader.py` | Builds the augmented data, trains, evaluates, exports |
| `frontend/detection/ai-model.js` | The trained model (generated) |
| `detection/ai/report.json` | Every number above (generated) |
| `detection/ai/expected_scores.json` | Each recorded rep's output, to check the browser grader against Python (generated) |
| `frontend/detection/ai-grade.js` | Browser grader: `aiScoreRep`, `aiScoreSession`, `gradeFeatures` |
| `detection/tests/ai.test.mjs` | Tests, including the known limits |
| `detection/ai/uco/` | 27 real people from UCOPhyRehab++: how the person-to-person spread is measured, and the before/after comparison |

Retrain after new PT-labelled clips are added to `detection/reference/`, or after the limits
in `exercises.js` change:

```
node detection/ai/export_limits.mjs
python3 detection/ai/train_ai_grader.py      # about a minute; needs numpy and scikit-learn
cd detection && npm test
```

## In the app

`frontend/detection-live.js` calls `aiScoreRep` for every finished rep. The rule-based score
is still computed beside it: `CAM.compare` holds both for every rep (with P(wrong) and the
distance), `?grader=rules` switches the app back to the rules, and an exercise without a model
falls back to them automatically. The rule-based form checks still supply the live cues and
the specific correction text.
