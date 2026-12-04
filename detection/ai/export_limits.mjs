// Writes limits.json: the team's error limits (object T in frontend/detection/exercises.js), as the
// per-rep measure each one applies to. train_ai_grader.py uses them to build synthetic wrong reps.
//   node detection/ai/export_limits.mjs      (run from the repo root)
import fs from "node:fs";
import { T } from "../../frontend/detection/exercises.js";
const L = (measure, op, limit, id) => ({ measure, op, limit, id });
const limits = {
  heel_slide: [L("hip_lift", ">", T.heel_slide.hipLift, "hip_lifts"), L("rise_s", "<", T.heel_slide.riseS, "too_fast")],
  straight_leg_raise: [L("knee_bend_top", ">", T.slr.kneeBend, "knee_bends"), L("trunk_move", ">", T.slr.trunkMove, "back_arches"), L("lift", ">", T.slr.tooHigh, "too_high")],
  sitting_knee_bend: [L("hip_forward", ">", T.sitting_bend.hipForward, "slides_forward")],
  standing_knee_bend: [L("thigh_forward", ">", T.standing_bend.thighForward, "thigh_swings"), L("trunk_lean", ">", T.standing_bend.trunkLean, "trunk_leans")],
  seated_knee_extension: [L("short_of_straight", ">", T.seated_ext.notStraight, "not_straight"), L("rise_s", "<", T.seated_ext.kickS, "kicks_fast"), L("lean_back", ">", T.seated_ext.leanBack, "leans_back")],
  sit_to_stand: [L("hands_on_thighs", ">", T.sit_to_stand.handsFrac, "pushes_hands"), L("trunk_lean_max", ">", T.sit_to_stand.trunkLean, "leans_far")],
  mini_squat: [L("depth", ">", T.mini_squat.tooDeep, "too_deep"), L("trunk_lean", ">", T.mini_squat.trunkLean, "trunk_leans")],
  step_up: [],
  glute_bridge: [L("top_line", ">", T.bridge.arch, "arches"), L("top_line", "<", T.bridge.partial, "partial")],
  side_lying_abduction: [L("pelvis_roll", ">", T.abduction.roll, "hip_rolls"), L("lift", ">", T.abduction.tooHigh, "too_high")],
};
fs.writeFileSync(new URL("./limits.json", import.meta.url), JSON.stringify(limits, null, 1) + "\n");
console.log("limits.json written:", Object.values(limits).flat().length, "limits");
