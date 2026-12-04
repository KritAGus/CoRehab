"""UCOPhyRehab++ -> side-view joint tracks for the three exercises that match the team's.
Reads dataset_3d_with_angles.json (motion-capture hip, knee, ankle in metres, y pointing down) and
ucophyrehab2_data.jsonl (per-repetition frame ranges and scores). Projects each recording onto the
plane the leg moves in, so the team's tracker can read it like a side-view video.
  python3 uco_export.py <data_dir> <out.json> [fps]
"""
import json, sys
import numpy as np
DATA, OUT = sys.argv[1], sys.argv[2]
FPS = float(sys.argv[3]) if len(sys.argv) > 3 else 25.0        # not stated in the dataset files; see README
MAP = {"01": "seated_knee_extension", "05": "seated_knee_extension", "03": "straight_leg_raise", "07": "straight_leg_raise",
       "04": "heel_slide", "08": "heel_slide"}
PX = 1000.0                                                     # pixels per metre in the projected picture

meta = {(m["subject_id"], m["exercise_id"]): m for m in map(json.loads, open(f"{DATA}/ucophyrehab2_data.jsonl"))}
out, skipped = [], []
for r in json.load(open(f"{DATA}/dataset_3d_with_angles.json"))["data"]:
    if r["exercise"] not in MAP: continue
    m = meta.get((r["folder"], r["exercise"]))
    if not r["frames"] or not m: skipped.append((r["folder"], r["exercise"], "no frames" if not r["frames"] else "no scores")); continue
    s = r["side"][0]
    fr = [f for f in r["frames"] if f.get("joints") and f["joints"].get("angle") is not None]
    P = {k: np.array([[float(f["joints"][f"{s}_{k}"][a]) for a in "xyz"] for f in fr]) for k in ("hip", "knee", "ankle")}
    # horizontal axis of the leg's plane: main direction of the knee and ankle relative to the hip, seen from above
    rel = np.vstack([P["knee"] - P["hip"], P["ankle"] - P["hip"]])[:, [0, 2]]
    u = np.linalg.svd(rel - rel.mean(0), full_matrices=False)[2][0]
    if (rel @ u).mean() < 0: u = -u
    origin = np.median(P["hip"], axis=0)
    proj = lambda p: np.column_stack([((p[:, [0, 2]] - origin[[0, 2]]) @ u) * PX + 600, (p[:, 1] - origin[1]) * PX + 600])
    Q = {k: proj(v) for k, v in P.items()}
    def ang2d(a, b, c):
        v1, v2 = a - b, c - b
        return np.degrees(np.arccos(np.clip((v1 * v2).sum(1) / np.linalg.norm(v1, axis=1) / np.linalg.norm(v2, axis=1), -1, 1)))
    a3 = np.array([f["joints"]["angle"] for f in fr])
    out.append(dict(subject=r["folder"], uco_exercise=r["exercise"], exercise=MAP[r["exercise"]], side=r["side"], position=r["position"],
                    sex=m["sex"], age_range=m["age_range"], fps=FPS,
                    plane_error_deg=float(np.abs(ang2d(Q["hip"], Q["knee"], Q["ankle"]) - a3).mean()),
                    frames=[dict(id=f["id"], hip=Q["hip"][i].round(1).tolist(), knee=Q["knee"][i].round(1).tolist(), ankle=Q["ankle"][i].round(1).tolist())
                            for i, f in enumerate(fr)],
                    reps=sorted(m["scores"], key=lambda x: x["init_frame"])))
json.dump(out, open(OUT, "w"))
pe = [o["plane_error_deg"] for o in out]
print(f"exported {len(out)} recordings, {len({o['subject'] for o in out})} people; skipped {skipped}")
print(f"knee angle in the projected picture vs 3D: mean abs difference {np.mean(pe):.1f} deg (worst recording {max(pe):.1f})")
