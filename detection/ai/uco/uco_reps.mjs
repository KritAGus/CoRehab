// Runs the UCO side-view joint tracks through the team's own tracker (engine.js + exercises.js), so the
// reps, measures and curves are defined exactly as in detection/reference/. Writes one reps CSV and one
// curves CSV per exercise, plus each rep's UCO score.
//   node uco_reps.mjs <repo root> <uco_tracks.json> <out dir>
import fs from "node:fs";
import path from "node:path";
const [V2, TRACKS, OUT] = process.argv.slice(2);
const det = (f) => path.join(V2, "frontend", "detection", f);
const { analyze } = await import(det("engine.js"));
const { EXERCISES } = await import(det("exercises.js"));
const { POINTS } = await import(det("geometry.js"));
const { repCurve } = await import(det("ai-grade.js"));

const hidden = [0, 0, 0];
const recs = JSON.parse(fs.readFileSync(TRACKS, "utf8"));
const byEx = {};
let lost = 0;
for (const rec of recs) {
  const side = rec.side, other = side === "left" ? "right" : "left";
  const frames = rec.frames.map((q) => {
    const f = { t: q.id / rec.fps, nose: hidden };
    for (const name of POINTS) f[name] = { left: hidden, right: hidden };
    for (const name of ["hip", "knee", "ankle"]) f[name] = { [side]: [...q[name], 1], [other]: hidden };
    // Leg raise needs a trunk line: lying flat, the trunk runs back from the hip along the couch.
    if (rec.exercise === "straight_leg_raise") f.shoulder = { [side]: [q.hip[0] - 500, q.hip[1], 1], [other]: hidden };
    return f;
  });
  const ex = EXERCISES[rec.exercise];
  const r = analyze(frames, ex, { view: "side", op: side, good: other, facing: 1, leg: side });
  const out = (byEx[rec.exercise] ??= { reps: [], curves: [], cols: new Set() });
  for (const rep of r.reps) {
    const peakFrame = Math.round(rep.rows[rep.peakIndex].t * rec.fps);
    const ann = rec.reps.find((a) => peakFrame >= a.init_frame && peakFrame < a.final_frame) ?? rec.reps.find((a) => peakFrame === a.final_frame);
    if (!ann) { lost++; continue; }
    const m = {};
    for (const [k, v] of Object.entries(rep)) if (typeof v === "number" && !["n", "peakIndex", "t_start", "t_end"].includes(k)) { m[k] = v; out.cols.add(k); }
    const clip = `uco_${rec.exercise}_P-uco-${String(rec.subject).padStart(2, "0")}_${side}`;
    out.reps.push({ clip, exercise: rec.exercise, view: "side", rep: rep.n, person: `uco-${String(rec.subject).padStart(2, "0")}`, side, sex: rec.sex,
      age_range: rec.age_range, uco_score: ann.score, ann_frames: ann.final_frame - ann.init_frame, ...m });
    out.curves.push({ clip, rep: rep.n, curve: repCurve(rep, r.signal.key) });
  }
}
fs.mkdirSync(OUT, { recursive: true });
for (const [ex, o] of Object.entries(byEx)) {
  const cols = ["clip", "exercise", "view", "rep", "person", "side", "sex", "age_range", "uco_score", "ann_frames", ...o.cols];
  fs.writeFileSync(path.join(OUT, `${ex}_reps.csv`), [cols.join(","), ...o.reps.map((r) => cols.map((c) => (typeof r[c] === "number" ? +r[c].toFixed(4) : r[c] ?? "")).join(","))].join("\n") + "\n");
  fs.writeFileSync(path.join(OUT, `${ex}_curves.csv`), [["clip", "rep", ...Array.from({ length: 101 }, (_, i) => `p${i}`)].join(","),
    ...o.curves.map((c) => [c.clip, c.rep, ...c.curve.map((v) => +v.toFixed(3))].join(","))].join("\n") + "\n");
  const people = new Set(o.reps.map((r) => r.person)).size;
  console.log(`${ex}: ${o.reps.length} reps from ${people} people`);
}
console.log("reps the tracker found outside any annotated repetition:", lost);
