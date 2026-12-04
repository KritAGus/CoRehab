"""Train the rep grader with real people from UCOPhyRehab++ and compare with the shipped model.
  python3 detection/ai/uco/compare.py            (then again with --uco-reps for the third configuration)
Good examples = the team's PT-approved reps + virtual people + (heel slide, seated knee extension,
straight leg raise only) re-centred UCO reps from 27 people. Wrong examples = injected errors, as before.
"""
import json, os, sys, warnings
import numpy as np
from sklearn.ensemble import GradientBoostingClassifier
HERE = os.path.dirname(os.path.abspath(__file__)); AI = os.path.dirname(HERE); sys.path.insert(0, HERE); sys.path.insert(0, AI)
import ai_model
from ai_model import load, GoodRep, person_spread, virtual_person, wrong_rep, within, FORM, LOGGED
from uco import load_uco, spread_from_people, recentre, good_only, MATCHED
warnings.filterwarnings("ignore")

REF = os.path.join(os.path.dirname(AI), "reference")
UCO = os.path.join(HERE, "reps")
N_VIRTUAL, P_LIMITS, NOVELTY_LIMITS = 15, [0.5, 0.8, 0.95], [2.5, 3.5, 5.0, 7.0]
SEED = int(os.environ.get("AI_SEED", 20261130))
grade_of = lambda v, limits: 5 - sum(v > lim for lim in limits)

class Grader:
    def fit(self, ex, cols, approved, limits, spread, seed, extra_good=()):
        rng = np.random.default_rng(seed)
        sds = {c: float(np.std([r["raw"][c] for r in approved])) for c in approved[0]["raw"] if c in FORM}
        virt = [virtual_person(r, spread, sds, limits, rng) for r in approved for _ in range(N_VIRTUAL)]
        good = list(approved) + virt + list(extra_good)
        self.good = GoodRep().fit(ex, cols, approved, spread_rows=good, limits=limits)
        wrong = [wrong_rep(g, limits, rng) for g in good]
        X = np.array([self.good.features(r["raw"], r["c"]) for r in good + wrong]); y = np.array([0] * len(good) + [1] * len(wrong))
        self.fill = np.nanmedian(X[y == 0], axis=0); X = np.where(np.isfinite(X), X, self.fill)
        self.clf = GradientBoostingClassifier(n_estimators=80, max_depth=2, learning_rate=0.1, subsample=0.8, random_state=seed).fit(X, y)
        self.n_good, self.n_wrong, self.n_real_people = len(good), len(wrong), len({r["person"] for r in list(approved) + list(extra_good)})
        return self
    def grade(self, raw, c):
        dev, worst, z = self.good.score(raw, c)
        x = self.good.features(raw, c); x = np.where(np.isfinite(x), x, self.fill)
        p = float(self.clf.predict_proba(x[None])[0, 1])
        return dict(grade=min(grade_of(dev, NOVELTY_LIMITS), grade_of(p, P_LIMITS)), p_wrong=p, deviation=dev, worst=worst)

def run(team, limits, uco_rc, use_uco, spread, seed=SEED, uco_raw=None):
    """All tests for one configuration. uco_rc: re-centred UCO reps per matched exercise."""
    res = dict(approved=[], wrong=[], team_new_person=[], uco_new_people=[], uco_injected=[], uco_rule_breakers=[], uco_low_score=[])
    for ex, d in team.items():
        good = [r for r in d["rows"] if r["ok"]]
        ug = good_only(uco_rc[ex], limits[ex]) if ex in uco_rc else []
        extra = ug if use_uco else []
        for i, r in enumerate(good):                                   # T1: held-out approved reps
            g = Grader().fit(ex, d["cols"], good[:i] + good[i + 1:], limits[ex], spread, seed + i, extra)
            res["approved"].append(g.grade(r["raw"], r["c"])["grade"])
        full = Grader().fit(ex, d["cols"], good, limits[ex], spread, seed, extra)
        for r in d["rows"]:                                             # T2: the PT's wrong reps
            if not r["ok"]: res["wrong"].append((ex, r["rep"], full.grade(r["raw"], r["c"])["grade"]))
        people = sorted({r["person"] for r in good})
        if len(people) >= 2:                                            # T3: the team's other person
            for a in people:
                tr = [r for r in good if r["person"] == a]; te = [r for r in good if r["person"] != a]
                g = Grader().fit(ex, d["cols"], tr, limits[ex], spread, seed, extra)
                res["team_new_person"] += [g.grade(r["raw"], r["c"])["grade"] for r in te]
        if ex in uco_rc:                                                # T4-T6: UCO people the model never saw (3 folds by person)
            ppl = sorted({r["person"] for r in uco_rc[ex]}); rng = np.random.default_rng(seed)
            for k in range(3):
                test_p = set(ppl[k::3])
                tr_extra = [r for r in ug if r["person"] not in test_p] if use_uco else []
                # the spread between people may only come from people who are not in the test fold
                sp_k = dict(spread, **spread_from_people({e: [r for r in uco_raw[e] if r["person"] not in test_p] for e in uco_raw})) if uco_raw else spread
                g = Grader().fit(ex, d["cols"], good, limits[ex], sp_k, seed + k, tr_extra)
                for r in uco_rc[ex]:
                    if r["person"] not in test_p: continue
                    ok_limits = within(limits[ex], r["raw"])
                    if r["score"] >= 4 and ok_limits:
                        res["uco_new_people"].append(g.grade(r["raw"], r["c"])["grade"])
                        w = wrong_rep(r, limits[ex], rng)
                        res["uco_injected"].append(g.grade(w["raw"], w["c"])["grade"])
                    elif not ok_limits: res["uco_rule_breakers"].append(g.grade(r["raw"], r["c"])["grade"])
                    else: res["uco_low_score"].append(g.grade(r["raw"], r["c"])["grade"])
    pct5 = lambda v: f"{sum(x == 5 for x in v)} of {len(v)}"
    down = lambda v: f"{sum(x < 5 for x in v)} of {len(v)}"
    return dict(approved_graded_5=pct5(res["approved"]), pt_wrong_marked_down=f"{sum(g < 5 for *_, g in res['wrong'])} of {len(res['wrong'])}",
                pt_wrong=[list(w) for w in res["wrong"]], team_other_person_graded_5=pct5(res["team_new_person"]),
                uco_unseen_people_good_reps_graded_5=pct5(res["uco_new_people"]), uco_unseen_people_injected_errors_marked_down=down(res["uco_injected"]),
                uco_reps_breaking_team_limits_marked_down=down(res["uco_rule_breakers"]), uco_score3_reps_marked_down=down(res["uco_low_score"]))

if __name__ == "__main__":
    limits = json.load(open(os.path.join(AI, "limits.json")))
    team = load(REF, limits); uco = load_uco(UCO)
    rng = np.random.default_rng(SEED)
    uco_rc = {ex: recentre(uco[ex], [r for r in team[ex]["rows"] if r["ok"]], team[ex]["cols"], rng) for ex in MATCHED}
    sp2 = person_spread(team); sp27 = dict(sp2, **spread_from_people(uco))
    configs = {"27_person_spread_plus_uco_reps": (True, sp27, uco)} if "--uco-reps" in sys.argv else {"shipped": (False, sp2, None), "27_person_spread": (False, sp27, uco)}
    out = {}
    for name, (use, sp, raw) in configs.items():
        runs = [run(team, limits, uco_rc, use, sp, seed, raw) for seed in (SEED, 1, 2, 3)]
        out[name] = runs
        print(f"\n{name}")
        for k in runs[0]:
            if k != "pt_wrong": print(f"   {k}: {[r[k] for r in runs]}")
        print("   pt_wrong grades:", [[g for *_, g in r["pt_wrong"]] for r in runs])
    rp = os.path.join(HERE, "comparison.json")
    prev = json.load(open(rp))["configs"] if os.path.exists(rp) else {}
    json.dump(dict(person_spread_2=sp2, person_spread_27=sp27, seeds=[SEED, 1, 2, 3], configs=dict(prev, **out)), open(rp, "w"), indent=1)
