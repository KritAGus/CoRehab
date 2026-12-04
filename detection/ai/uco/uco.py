"""UCO people as training data. Loads the reps made by uco_reps.mjs and adapts them to the team's data."""
import csv, os
import numpy as np
from ai_model import TIMING, AMOUNT_UP, AMOUNT_DOWN, within, shape

MATCHED = ("heel_slide", "seated_knee_extension", "straight_leg_raise")
NOT_MEASURED = {"lean_back", "trunk_move"}        # UCO has no trunk markers
STR = ("clip", "exercise", "view", "person", "side", "sex", "age_range")

def load_uco(reps_dir):
    out = {}
    for ex in MATCHED:
        reps = list(csv.DictReader(open(os.path.join(reps_dir, f"{ex}_reps.csv"))))
        curves = {(r["clip"], r["rep"]): [float(r[f"p{i}"]) for i in range(101)] for r in csv.DictReader(open(os.path.join(reps_dir, f"{ex}_curves.csv")))}
        rows = []
        for r in reps:
            raw = {k: (float(v) if v != "" else np.nan) for k, v in r.items() if k not in STR and k not in ("rep", "uco_score", "ann_frames")}
            for k in NOT_MEASURED: raw.pop(k, None)
            rows.append(dict(clip=r["clip"], rep=int(r["rep"]), person=r["person"], score=float(r["uco_score"]), raw=raw, c=np.array(curves[(r["clip"], r["rep"])]), ok=True))
        out[ex] = rows
    return out

def spread_from_people(uco):
    """How much PEOPLE differ, from 27 people: sd across people of each person's median (log for tempo and range)."""
    tempo, amount = [], []
    for ex, rows in uco.items():
        people = sorted({r["person"] for r in rows})
        med = lambda p, c: np.median([r["raw"][c] for r in rows if r["person"] == p])
        tempo += [np.std([np.log(med(p, c)) for p in people]) for c in TIMING]
        amount.append(np.std([np.log(med(p, "excursion")) for p in people]))
    return dict(tempo=float(np.mean(tempo)), amount=float(np.mean(amount)))

def recentre(rows, team_rows, cols, rng):
    """Put UCO reps on the team's scale. UCO was measured with motion capture and no PT; the team's reps with
    the tablet camera and a PT. So the CENTRE of every measure comes from the team's approved reps and the
    SPREAD between people comes from UCO. Measures UCO could not record are drawn from the team's reps."""
    out = [dict(r, raw=dict(r["raw"])) for r in rows]
    keys = [k for k in team_rows[0]["raw"]]
    for k in keys:
        t = np.array([x["raw"][k] for x in team_rows], float)
        if not np.isfinite(t).all(): continue
        if k not in rows[0]["raw"]:                              # not measured in UCO
            for r in out: r["raw"][k] = float(rng.choice(t))
            continue
        u = np.array([x["raw"][k] for x in rows], float)
        if k in TIMING or k == "excursion":                       # ratio scale: shift in logs
            f = np.exp(np.median(np.log(np.maximum(t, 1e-3))) - np.median(np.log(np.maximum(u, 1e-3))))
            for r in out: r["raw"][k] = r["raw"][k] * f
        else:
            d = np.median(t) - np.median(u)
            for r in out: r["raw"][k] = r["raw"][k] + d
    return out

def good_only(rows, limits, min_score=4.0):
    """UCO reps usable as good examples: scored 4 or 5 in UCO and breaking none of the team's error limits."""
    return [r for r in rows if r["score"] >= min_score and within(limits, r["raw"])]

def shape_spread(rows):
    """How much curve shapes differ: mean RMS distance of each shape from the average shape."""
    S = np.array([shape(r["c"]) for r in rows])
    return float(np.sqrt(((S - S.mean(0)) ** 2).mean(1)).mean())
