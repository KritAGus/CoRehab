// AI rep grader (frontend/detection/ai-grade.js + ai-model.js).
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import { AI_MODEL } from "../../frontend/detection/ai-model.js";
import { gradeFeatures, aiScoreRep, aiScoreSession, repCurve, reasonFor, AI_TIPS } from "../../frontend/detection/ai-grade.js";
import { FIX_TEXT } from "../../frontend/detection/score.js";
import { ORDER } from "../../frontend/detection/exercises.js";
import { CASES, run } from "./run_all.mjs";

const expected = JSON.parse(fs.readFileSync(new URL("../ai/expected_scores.json", import.meta.url), "utf8"));
const report = JSON.parse(fs.readFileSync(new URL("../ai/report.json", import.meta.url), "utf8"));
const worstOf = (g) => g.z.slice().sort((a, b) => Math.abs(b.z) - Math.abs(a.z))[0];

test("all 10 exercises have a trained model", () => {
  for (const ex of ORDER) {
    const m = AI_MODEL.exercises[ex];
    assert.ok(m?.reps >= 8 && m.trees.length > 0 && m.good_examples > m.reps && m.wrong_examples > 0, ex);
  }
});

test("the browser grader matches the Python trainer on every recorded rep (grade, P(wrong), distance)", () => {
  let n = 0;
  for (const [ex, reps] of Object.entries(expected)) for (const r of reps) {
    const g = gradeFeatures(ex, r.measures, r.curve);
    assert.ok(Math.abs(g.p_wrong - r.p_wrong) < 1e-3, `${ex} rep ${r.rep}: P js ${g.p_wrong} vs python ${r.p_wrong}`);
    assert.ok(Math.abs(g.deviation - r.deviation) < 2e-3, `${ex} rep ${r.rep}: distance js ${g.deviation} vs python ${r.deviation}`);
    assert.equal(g.grade, r.grade, `${ex} rep ${r.rep}`);
    n++;
  }
  assert.equal(n, 140);
});

test("every PT-approved rep in the recordings grades 5", () => {
  for (const [ex, reps] of Object.entries(expected)) for (const r of reps) {
    if (r.pt_label.trim() === "correct") assert.equal(r.grade, 5, `${ex} rep ${r.rep}`);
  }
});

test("report: held-out approved reps, wrong reps and new-person figures are the ones the README quotes", () => {
  const s = report.configs.both_augmentations.summary;
  assert.equal(s.approved_total, 136);
  assert.ok(s.approved_5 >= 134);
  assert.equal(s.wrong_marked_down, 3);
  assert.ok(report.seed_range.new_person_5[0] >= 28, "new person, worst seed");
  // augmentation must beat no augmentation on new people, or it has no reason to exist
  assert.ok(s.new_person_5 > report.configs.one_class_only.summary.new_person_5);
});

test("the PT's wrong reps (never trained on): trunk lean x2 and one 'too high' are marked down, for the right reason", () => {
  for (const [ex, rep, reason] of [["standing_knee_bend", 11, "trunk_leans"], ["standing_knee_bend", 12, "trunk_leans"], ["side_lying_abduction", 2, "too_far"]]) {
    const r = expected[ex].find((x) => x.rep === rep && x.pt_label.includes("wrong"));
    const g = gradeFeatures(ex, r.measures, r.curve), w = worstOf(g);
    assert.ok(g.grade < 5, `${ex} rep ${rep} graded ${g.grade}`);
    assert.equal(reasonFor(w.name, w.z), reason);
  }
});

test("known limit: the 'too high' rep that is half a degree over the limit is NOT caught (kept so the README stays honest)", () => {
  const r = expected.side_lying_abduction.find((x) => x.rep === 10);
  assert.ok(r.pt_label.includes("wrong"));
  assert.equal(gradeFeatures("side_lying_abduction", r.measures, r.curve).grade, 5);
});

const typical = (ex) => { const reps = expected[ex].filter((r) => r.grade === 5); return reps[Math.floor(reps.length / 2)]; };

test("further and slower than the PT reps is still a 5; so is an uneven pace", () => {
  const r = typical("heel_slide");
  const more = { ...r.measures, excursion: r.measures.excursion * 1.2, knee_bend: r.measures.knee_bend + 0.2 * r.measures.excursion,
    duration_s: r.measures.duration_s * 2, rise_s: r.measures.rise_s * 2, return_s: r.measures.return_s * 2 };
  assert.equal(gradeFeatures("heel_slide", more, r.curve).grade, 5);
  const n = r.curve.length, held = r.curve.map((_, i) => r.curve[Math.round((n - 1) * Math.min(1, (i / (n - 1)) ** 1.5))]);   // slow start
  assert.equal(gradeFeatures("heel_slide", r.measures, held).grade, 5);
});

test("far too little movement, a rushed rep and a form fault each lower the grade and name the reason", () => {
  const r = typical("heel_slide");
  const cases = [
    [{ excursion: r.measures.excursion * 0.4, knee_bend: r.measures.knee_bend - 0.6 * r.measures.excursion }, "less_movement"],
    [{ duration_s: r.measures.duration_s * 0.3, rise_s: r.measures.rise_s * 0.3, return_s: r.measures.return_s * 0.3 }, "much_quicker"],
    [{ hip_lift: 0.2 }, "hip_lifts"],
  ];
  for (const [over, reason] of cases) {
    const g = gradeFeatures("heel_slide", { ...r.measures, ...over }, r.curve), w = worstOf(g);
    assert.ok(g.grade < 5, `${reason}: graded ${g.grade} (P ${g.p_wrong.toFixed(2)})`);
    assert.equal(reasonFor(w.name, w.z), reason);
  }
});

test("every error limit the team defined: a rep 30% past it is marked down", () => {
  const limits = JSON.parse(fs.readFileSync(new URL("../ai/limits.json", import.meta.url), "utf8"));
  for (const [ex, list] of Object.entries(limits)) for (const l of list) {
    const r = typical(ex), m = { ...r.measures };
    const v = l.op === ">" ? l.limit * 1.3 : l.limit * 0.7;
    if (["lift", "depth", "top_line"].includes(l.measure)) { const d = v - m[l.measure]; m.excursion += d; if ("peak" in m) m.peak += d; }
    m[l.measure] = v;
    const g = gradeFeatures(ex, m, r.curve);
    assert.ok(g.grade < 5, `${ex} ${l.id}: ${l.measure}=${v} graded ${g.grade} (P ${g.p_wrong.toFixed(2)})`);
  }
});

test("every reason the grader can give has words for the patient", () => {
  for (const m of Object.values(AI_MODEL.exercises)) for (const name of m.names) for (const z of [-3, 3]) {
    const id = reasonFor(name, z);
    assert.ok(FIX_TEXT[id] ?? AI_TIPS[id], `${name} ${z} -> ${id}`);
  }
});

test("end to end: reps from the engine get a 1-5 grade for every exercise and view (synthetic bodies)", () => {
  for (const ex of ORDER) for (const view of Object.keys(CASES[ex])) {
    const result = run(ex, view, null);
    assert.ok(result.reps.length >= 3, `${ex}/${view}`);
    const curve = repCurve(result.reps[0], result.signal.key);
    assert.equal(curve.length, 101);
    assert.ok(curve.every(Number.isFinite));
    const s = aiScoreSession(result, ex);
    assert.equal(s.reps.length, result.reps.length);
    for (const r of s.reps) {
      assert.ok(Number.isInteger(r.score) && r.score >= 1 && r.score <= 5 && Number.isFinite(r.deviation) && r.p_wrong >= 0 && r.p_wrong <= 1, `${ex}/${view} ${JSON.stringify(r)}`);
      if (r.score < 5) assert.ok(r.reasons.length >= 1, `${ex}/${view}: a grade below 5 needs a reason`);
    }
  }
});

test("an exercise without a model returns no AI score (the app then falls back to the rules)", () => {
  assert.equal(aiScoreRep({ n: 1, rows: [] }, "not_an_exercise", { key: "knee" }).score, null);
});
