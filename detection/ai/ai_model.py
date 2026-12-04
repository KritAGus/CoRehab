"""Shared pieces of the AI grader: data loading, features, the good-rep model and the augmentations."""
import csv, glob, os
import numpy as np

META = {"clip", "exercise", "view", "rep", "start_video_s", "end_video_s", "app_flags", "pt_label"}
NOT_FEATURES = {"peak", "knee_max", "knee_at_start", "knee_at_top", "hand_on_rail"}
# Which direction of a measure is the harmful one. "high": larger is worse (error-like);
# "low": smaller is worse (less movement, faster). Unlisted measures count both ways.
HIGH = {"hip_lift", "knee_bend_top", "trunk_move", "hip_forward", "thigh_forward", "trunk_lean", "short_of_straight", "lean_back",
        "trunk_lean_max", "hands_on_thighs", "weight_shift", "valgus_left", "valgus_right", "valgus", "hip_drop", "pelvis_tilt",
        "pelvis_roll", "knee_at_stand"}
LOW = {"excursion", "knee_bend", "lift", "depth", "body_rise", "duration_s", "rise_s", "return_s"}
# Exercises where going too far is itself an error: the amount counts both ways there.
TOO_FAR = {"straight_leg_raise": {"lift", "excursion"}, "side_lying_abduction": {"lift", "excursion"},
           "mini_squat": {"depth", "excursion"}, "glute_bridge": {"top_line", "excursion"}}
TIMING = ("duration_s", "rise_s", "return_s")
LOGGED = set(TIMING)                       # times are compared as ratios, so they are logged
AMOUNT_UP = {"excursion", "knee_bend", "lift", "depth", "body_rise", "top_line"}   # grow when the rep goes further
AMOUNT_DOWN = {"short_of_straight", "knee_at_stand"}                                # shrink when the rep goes further
FORM = HIGH - AMOUNT_DOWN

def side_of(ex, col):
    if col in TOO_FAR.get(ex, ()): return "both"
    return "high" if col in HIGH else "low" if col in LOW else "both"

def load(ref_dir, limits=None):
    """{exercise: {cols: feature measures, rows: [{clip, rep, person, ok, label, raw: {measure: value}, c: curve}]}}
    limits: the team's error limits; a measure with a limit stays a feature even if it never varied
    in the recordings (e.g. hands on thighs was always 0), so its error can still be learned."""
    data = {}
    for f in sorted(glob.glob(os.path.join(ref_dir, "*", "*_reps.csv"))):
        ex = os.path.basename(os.path.dirname(f))
        reps = list(csv.DictReader(open(f, encoding="utf-8-sig")))
        curves = {(r["clip"], r["rep"]): [float(r[f"p{i}"]) for i in range(101)]
                  for r in csv.DictReader(open(f.replace("_reps.csv", "_curves.csv"), encoding="utf-8-sig"))}
        num = [c for c in reps[0] if c not in META]
        rows = [dict(clip=r["clip"], rep=int(r["rep"]), person=r["clip"].split("_P-anon-")[1][:2], ok=r["pt_label"].strip() == "correct",
                     label=r["pt_label"], raw={c: (float(r[c]) if r[c] not in ("", "nan", "true", "false") else np.nan) for c in num},
                     c=np.array(curves[(r["clip"], r["rep"])])) for r in reps]
        # feature measures: drop constants and near-duplicates (e.g. lift == peak == excursion + start)
        cand = [c for c in num if c not in NOT_FEATURES]
        M = np.array([[r["raw"][c] for c in cand] for r in rows]); keep = []
        limited = {l["measure"] for l in (limits or {}).get(ex, [])}
        for j in range(M.shape[1]):
            if not np.isfinite(M[:, j]).all(): continue
            if np.std(M[:, j]) < 1e-9:
                if cand[j] in limited: keep.append(j)
                continue
            if any(np.std(M[:, k]) > 1e-9 and abs(np.corrcoef(M[:, j], M[:, k])[0, 1]) > 0.995 for k in keep): continue
            keep.append(j)
        data[ex] = dict(cols=[cand[j] for j in keep], rows=rows)
    return data

def measures(cols, raw):
    """Feature vector of the measures (times logged)."""
    return np.array([np.log(max(raw[c], 0.05)) if c in LOGGED else raw[c] for c in cols], float)

def shape(c):
    """Shape of the movement only: starts at 0, largest swing = 1 (how far is a separate feature)."""
    c = np.asarray(c, float) - c[0]
    return c / (np.abs(c).max() or 1.0)

def rscale(x):
    med = np.nanmedian(x, axis=0)
    mad = 1.4826 * np.nanmedian(np.abs(x - med), axis=0)
    floor = np.maximum(0.25 * np.nanstd(x, axis=0), 0.02 * np.maximum(np.abs(med), 1e-6)) + 1e-9
    return med, np.maximum(mad, floor)

class GoodRep:
    """One-class model of an approved rep. Curve shape -> 2 principal components + leftover (fitted on
    the REAL approved reps); robust centre/spread of every feature (fitted on `spread_rows`, which may
    add virtual people). score = RMS of the harmful-side z."""
    K = 2
    def fit(self, ex, cols, rows, spread_rows=None, kappa=1.0, limits=()):
        self.ex, self.cols, self.kappa = ex, cols, kappa
        C = np.array([shape(r["c"]) for r in rows])
        self.cmean = C.mean(0); X = C - self.cmean
        k = max(1, min(self.K, len(C) - 2)); self.pc = np.linalg.svd(X, full_matrices=False)[2][:k]
        self.names = list(cols) + [f"shape_{i + 1}" for i in range(k)] + ["shape_other"]
        self.sides = [side_of(ex, c) for c in cols] + ["both"] * k + ["high"]
        self.n = len(rows)
        F = np.array([self.features(r["raw"], r["c"]) for r in (spread_rows or rows)])
        if spread_rows is None:        # leftover of the reps the PCs were fitted to is optimistic: widen it
            F[:, -1] *= len(C) / max(1, len(C) - k - 1)
        self.med, self.sd = rscale(F)
        for l in limits:               # a measure that never varied has no spread of its own: put its limit 3 sd away
            if l["measure"] in cols:
                i = cols.index(l["measure"])
                if np.std(F[:, i]) < 1e-9: self.sd[i] = max(self.sd[i], abs(l["limit"] - self.med[i]) / 3)
        return self
    def features(self, raw, c):
        x = shape(c) - self.cmean; s = x @ self.pc.T
        return np.concatenate([measures(self.cols, raw), s, [np.sqrt(((x - s @ self.pc) ** 2).mean())]])
    def z(self, raw, c):
        z = np.nan_to_num((self.features(raw, c) - self.med) / (self.sd * self.kappa))
        for i, sd in enumerate(self.sides):
            if sd == "high": z[i] = max(z[i], 0.0)
            elif sd == "low": z[i] = min(z[i], 0.0)
        return z
    def score(self, raw, c):
        z = self.z(raw, c); i = int(np.argmax(np.abs(z)))
        return float(np.sqrt((z ** 2).mean())), self.names[i], float(z[i])

# ---------------------------------------------------------------- augmentation
def person_spread(data, exclude=None):
    """How much two PEOPLE differ, learned from the exercises recorded from two people: the gap between
    the two people's medians, per kind of measure. tempo and amount as log ratios, form in units of the
    spread within one person. Returns sd of a person effect for each kind. `exclude`: leave an exercise out."""
    tempo, amount, form = [], [], []
    for ex, d in data.items():
        if ex == exclude: continue
        good = [r for r in d["rows"] if r["ok"]]
        people = sorted({r["person"] for r in good})
        if len(people) < 2: continue
        a, b = ([r["raw"] for r in good if r["person"] == p] for p in people[:2])
        med = lambda rs, c: np.median([r[c] for r in rs])
        for c in d["cols"]:
            if c in TIMING: tempo.append(abs(np.log(med(a, c) / med(b, c))))
            elif c == "excursion": amount.append(abs(np.log(med(a, c) / med(b, c))))
            elif c in FORM:
                within = np.sqrt((np.var([r[c] for r in a]) + np.var([r[c] for r in b])) / 2) + 1e-9
                form.append(abs(med(a, c) - med(b, c)) / within)
    # the gap between two people is about sqrt(2) person-sds
    f = lambda v, default: float(np.mean(v) / np.sqrt(2)) if v else default
    return dict(tempo=f(tempo, 0.2), amount=f(amount, 0.1), form=f(form, 1.0))

def smooth_noise(n, rng, waves=3):
    """Slow random wiggle (a few low-frequency sines), about unit size."""
    u = np.linspace(0, 1, n)
    return sum(rng.normal(0, 1 / (k + 1)) * np.sin(np.pi * (k + 1) * u + rng.uniform(0, 2 * np.pi)) for k in range(waves))

def time_warp(c, rng, strength):
    """Same movement, different pacing: time is stretched and squeezed smoothly (a longer hold at the
    top, a slower start, a quicker return...). Standard time-warping augmentation for time series."""
    n = len(c); step = np.exp(strength * smooth_noise(n, rng))
    w = np.concatenate([[0], np.cumsum(step[1:])]); w /= w[-1]
    u = np.linspace(0, 1, n)
    return np.interp(w, u, c)

def magnitude_warp(c, rng, strength):
    """Small slow bumps in the path itself (ends untouched). Standard magnitude-warping augmentation."""
    u = np.linspace(0, 1, len(c))
    return c + strength * np.ptp(c) * smooth_noise(len(c), rng) * np.sin(np.pi * u)

def scale_amount(raw, a):
    """The rep goes `a` times as far: every measure tied to how far moves with it."""
    out = dict(raw); d = (a - 1) * raw["excursion"]
    for c in raw:
        if c == "excursion": out[c] = raw[c] * a
        elif c in AMOUNT_UP: out[c] = raw[c] + d
        elif c in AMOUNT_DOWN: out[c] = max(0.0, raw[c] - d)
    return out

def within(limits, raw):
    """True if the rep breaks none of the team's error limits."""
    return all(not (raw[l["measure"]] > l["limit"] if l["op"] == ">" else raw[l["measure"]] < l["limit"]) for l in limits if l["measure"] in raw)

# Curve augmentation strengths. Chosen so the virtual curves vary about as much as the real approved
# curves do (several approved reps have a pause or an uneven pace); see report.json "configs".
CURVE_AUG = dict(time=0.45, magnitude=0.035, jitter=0.004)

def virtual_person(row, sp, sds, limits, rng):
    """A rep as another body might do it: own tempo, own range, own posture, own pacing. Still a good rep:
    it is redrawn until it breaks none of the error limits."""
    for _ in range(30):
        raw = scale_amount(row["raw"], float(np.exp(rng.normal(0, sp["amount"]))))
        tempo = float(np.exp(rng.normal(0, sp["tempo"])))
        for c in TIMING:
            if c in raw: raw[c] = raw[c] * tempo * float(np.exp(rng.normal(0, 0.05)))
        for c in raw:
            if c in FORM and c in sds: raw[c] = raw[c] + rng.normal(0, sp["form"]) * sds[c]
        if within(limits, raw): break
    else: raw = dict(row["raw"])
    c = magnitude_warp(time_warp(row["c"], rng, CURVE_AUG["time"]), rng, CURVE_AUG["magnitude"])
    c = c + rng.normal(0, CURVE_AUG["jitter"], len(c)) * np.ptp(c)
    return dict(raw=raw, c=c, ok=True)

def wrong_rep(row, limits, rng):
    """A rep with an error injected. Errors are the team's own definitions: one of the exercise's limits
    broken (by at least 10%, so there is a gap to the good reps), a rushed rep, or far too little movement.
    An uneven or jerky curve is NOT treated as an error: the PT approved several such reps."""
    raw, c = dict(row["raw"]), np.array(row["c"], float)
    kinds = [("limit", l) for l in limits if l["measure"] in raw] + [("rushed", None), ("little", None)]
    for _ in range(1 if rng.random() < 0.8 else 2):
        kind, l = kinds[rng.integers(len(kinds))]
        if kind == "limit":
            m = l["measure"]
            new = l["limit"] * (1 + rng.uniform(0.1, 0.8)) if l["op"] == ">" else l["limit"] * rng.uniform(0.35, 0.9)
            if m in AMOUNT_UP and raw["excursion"] > 0: raw = scale_amount(raw, max(0.05, 1 + (new - raw[m]) / raw["excursion"]))
            elif m in TIMING:
                if "duration_s" in raw and m != "duration_s": raw["duration_s"] = max(0.3, raw["duration_s"] - (raw[m] - new))
                raw[m] = new
            else: raw[m] = new
        elif kind == "rushed":
            k = rng.uniform(0.25, 0.5)
            for t in TIMING:
                if t in raw: raw[t] *= k
        else: raw = scale_amount(raw, rng.uniform(0.3, 0.55))
    return dict(raw=raw, c=c, ok=False)
