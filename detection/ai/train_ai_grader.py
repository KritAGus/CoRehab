"""Train the AI rep grader on augmented data and export it for the browser.

  node detection/ai/export_limits.mjs && python3 detection/ai/train_ai_grader.py      (run from the repo root)

Reads   detection/reference/<exercise>/<exercise>_reps.csv and _curves.csv   (PT-labelled reps)
        detection/ai/limits.json                                             (the team's error limits)
Writes  frontend/detection/ai-model.js      the trained model, loaded by ai-grade.js
        detection/ai/report.json            evaluation numbers quoted in the README
        detection/ai/expected_scores.json   every recorded rep's output, to check the JS grader against Python

Training data per exercise:
  good  = the PT-approved reps + virtual people (the same reps as another body might do them)
  wrong = synthetic: a good rep with one of the team's errors injected
The 4 reps the PT marked wrong are NEVER trained on; they are only used to test.
Needs numpy and scikit-learn.
"""
import json, os, sys, warnings
import numpy as np
from sklearn.ensemble import GradientBoostingClassifier
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from ai_model import load, GoodRep, person_spread, virtual_person, wrong_rep, LOGGED, FORM
warnings.filterwarnings("ignore")

ROOT = os.path.dirname(os.path.dirname(HERE))
N_VIRTUAL = 15                              # virtual people per approved rep
P_LIMITS = [0.5, 0.8, 0.95]                 # P(wrong) from the classifier -> grade 5,4,3,2 (it never gives a 1 by itself)
NOVELTY_LIMITS = [2.5, 3.5, 5.0, 7.0]       # distance from every good rep -> grade (catches what no synthetic error covers)
SEED = int(os.environ.get("AI_SEED", 20261130))

UCO_SPREAD = os.path.join(HERE, "uco", "person_spread.json")
USE_UCO = os.path.exists(UCO_SPREAD) and "--team-spread" not in sys.argv

def people_spread(data, exclude=None):
    """How much people differ. Posture ("form") still comes from the team's two people. Tempo and range come
    from 27 people in the public UCOPhyRehab++ recordings when uco/person_spread.json is there (see uco/README.md)."""
    sp = person_spread(data, exclude)
    if USE_UCO:
        u = json.load(open(UCO_SPREAD)); sp = dict(sp, tempo=u["tempo"], amount=u["amount"])
    return sp

def grade_of(v, limits): return 5 - sum(v > lim for lim in limits)

class Grader:
    def fit(self, ex, cols, approved, limits, spread, seed, virtual=True, classifier=True):
        rng = np.random.default_rng(seed)
        sds = {c: float(np.std([r["raw"][c] for r in approved])) for c in approved[0]["raw"] if c in FORM}
        virt = [virtual_person(r, spread, sds, limits, rng) for r in approved for _ in range(N_VIRTUAL)] if virtual else []
        good = list(approved) + virt
        self.good = GoodRep().fit(ex, cols, approved, spread_rows=good if virtual else None, limits=limits)
        self.n_good, self.n_wrong, self.clf = len(good), 0, None
        if classifier:
            wrong = [wrong_rep(g, limits, rng) for g in good for _ in range(1 if virtual else N_VIRTUAL)]
            X = np.array([self.good.features(r["raw"], r["c"]) for r in good + wrong]); y = np.array([0] * len(good) + [1] * len(wrong))
            self.fill = np.nanmedian(X[y == 0], axis=0); X = np.where(np.isfinite(X), X, self.fill)
            self.clf = GradientBoostingClassifier(n_estimators=80, max_depth=2, learning_rate=0.1, subsample=0.8, random_state=seed).fit(X, y)
            self.n_wrong = len(wrong)
        return self
    def grade(self, raw, c):
        dev, worst, z = self.good.score(raw, c)
        g = grade_of(dev, NOVELTY_LIMITS); p = None
        if self.clf is not None:
            x = self.good.features(raw, c); x = np.where(np.isfinite(x), x, self.fill)
            p = float(self.clf.predict_proba(x[None])[0, 1]); g = min(g, grade_of(p, P_LIMITS))
        return dict(grade=g, p_wrong=p, deviation=dev, worst=worst, z=z)

def evaluate(data, limits, virtual, classifier):
    """Held-out approved reps, the PT's wrong reps, and a new person, for one configuration."""
    out = dict(approved=[], wrong=[], new_person=[])
    for ex, d in data.items():
        good = [r for r in d["rows"] if r["ok"]]
        sp = people_spread(data)
        for i, r in enumerate(good):                           # leave one approved rep out
            g = Grader().fit(ex, d["cols"], good[:i] + good[i + 1:], limits[ex], sp, SEED + i, virtual, classifier)
            out["approved"].append(dict(exercise=ex, **{k: v for k, v in g.grade(r["raw"], r["c"]).items() if k in ("grade", "worst")}))
        full = Grader().fit(ex, d["cols"], good, limits[ex], sp, SEED, virtual, classifier)
        for r in d["rows"]:
            if not r["ok"]:
                q = full.grade(r["raw"], r["c"])
                out["wrong"].append(dict(exercise=ex, rep=r["rep"], pt_label=r["label"], grade=q["grade"], p_wrong=None if q["p_wrong"] is None else round(q["p_wrong"], 2), deviation=round(q["deviation"], 2), worst=q["worst"]))
        people = sorted({r["person"] for r in good})
        if len(people) >= 2:                                   # new person: how people differ is learned from the OTHER exercises only
            sp_x = people_spread(data, exclude=ex)
            for a in people:
                tr = [r for r in good if r["person"] == a]; te = [r for r in good if r["person"] != a]
                g = Grader().fit(ex, d["cols"], tr, limits[ex], sp_x, SEED, virtual, classifier)
                gr = [g.grade(r["raw"], r["c"])["grade"] for r in te]
                out["new_person"].append(dict(exercise=ex, trained_on=f"P{a}", reps_trained=len(tr), other_person_reps=len(te),
                                              graded_5=gr.count(5), graded_4=gr.count(4), graded_3_or_less=sum(x <= 3 for x in gr)))
    a = [x["grade"] for x in out["approved"]]
    out["summary"] = dict(approved_5=a.count(5), approved_4=a.count(4), approved_3_or_less=sum(x <= 3 for x in a), approved_total=len(a),
                          wrong_marked_down=sum(w["grade"] < 5 for w in out["wrong"]), wrong_total=len(out["wrong"]),
                          new_person_5=sum(x["graded_5"] for x in out["new_person"]), new_person_total=sum(x["other_person_reps"] for x in out["new_person"]))
    return out

def export_tree(t):
    tr = t.tree_
    return dict(f=tr.feature.tolist(), t=[float(x) for x in tr.threshold], l=tr.children_left.tolist(), r=tr.children_right.tolist(),
                v=[float(f"{x:.6g}") for x in tr.value[:, 0, 0]])

if __name__ == "__main__":
    limits = json.load(open(os.path.join(HERE, "limits.json")))
    data = load(os.path.join(ROOT, "detection", "reference"), limits)
    configs = {"one_class_only": (False, False), "wrong_reps_only": (False, True), "virtual_people_only": (True, False), "both_augmentations": (True, True)}
    if "--quick" in sys.argv: configs = {"both_augmentations": (True, True)}
    report = dict(p_limits=P_LIMITS, novelty_limits=NOVELTY_LIMITS, virtual_people_per_rep=N_VIRTUAL, person_spread=people_spread(data), person_spread_team_only=person_spread(data), person_spread_source=json.load(open(UCO_SPREAD))["source"] if USE_UCO else "the team's two people", configs={})
    for name, (v, c) in configs.items():
        report["configs"][name] = evaluate(data, limits, v, c)
        s = report["configs"][name]["summary"]
        print(f"{name:20s} approved 5/4/<=3: {s['approved_5']}/{s['approved_4']}/{s['approved_3_or_less']}  wrong marked down: {s['wrong_marked_down']}/{s['wrong_total']} "
              f"{[w['grade'] for w in report['configs'][name]['wrong']]}  new person graded 5: {s['new_person_5']}/{s['new_person_total']}  {[(x['graded_5'], x['graded_4'], x['graded_3_or_less']) for x in report['configs'][name]['new_person']]}")
    # The augmentations are random: repeat the final configuration with other seeds and keep the range.
    sweep = [report["configs"]["both_augmentations"]["summary"]]
    for sd in (1, 2, 3):
        SEED = sd; sweep.append(evaluate(data, limits, True, True)["summary"])
    SEED = int(os.environ.get("AI_SEED", 20261130))
    report["seed_range"] = {k: [min(x[k] for x in sweep), max(x[k] for x in sweep)] for k in ("approved_5", "wrong_marked_down", "new_person_5")}
    print("over 4 seeds:", report["seed_range"])
    if "--no-export" in sys.argv: sys.exit()

    # ---- final model: both augmentations, all approved reps
    r5 = lambda a: [float(f"{x:.5g}") for x in np.asarray(a, float).ravel()]
    model, expected, sp = {}, {}, people_spread(data)
    report["exercises"] = {}
    for ex, d in data.items():
        good = [r for r in d["rows"] if r["ok"]]
        g = Grader().fit(ex, d["cols"], good, limits[ex], sp, SEED)
        G, clf = g.good, g.clf
        prior = float(clf.init_.class_prior_[1]); init = float(np.log(prior / (1 - prior)))
        model[ex] = dict(reps=len(good), people=len({r["person"] for r in good}), good_examples=g.n_good, wrong_examples=g.n_wrong,
                         names=G.names, sides=G.sides, logged=[n in LOGGED for n in G.names], med=r5(G.med), sd=r5(G.sd),
                         curve_mean=r5(G.cmean), curve_pcs=[r5(p) for p in G.pc], fill=r5(g.fill),
                         init=init, rate=clf.learning_rate, trees=[export_tree(t[0]) for t in clf.estimators_])
        imp = sorted(zip(G.names, clf.feature_importances_), key=lambda x: -x[1])[:4]
        report["exercises"][ex] = dict(approved_reps=len(good), people=model[ex]["people"], good_examples=g.n_good, wrong_examples=g.n_wrong,
                                       features=G.names, top_features=[[n, round(float(v), 2)] for n, v in imp])
        expected[ex] = []
        for r in d["rows"]:
            q = g.grade(r["raw"], r["c"])
            expected[ex].append(dict(clip=r["clip"], rep=r["rep"], pt_label=r["label"], measures={k: (None if not np.isfinite(v) else float(v)) for k, v in r["raw"].items()},
                                     curve=[float(v) for v in r["c"]], grade=q["grade"], p_wrong=round(q["p_wrong"], 5), deviation=round(q["deviation"], 4)))
    head = ("// GENERATED by detection/ai/train_ai_grader.py from detection/reference/ (PT-labelled reps) and detection/ai/limits.json.\n"
            "// Do not edit by hand. Per exercise: a gradient-boosted classifier (good rep vs wrong rep, trained on augmented data)\n"
            "// and a one-class model of the good reps. See detection/ai/README.md for what it can and cannot do.\n")
    with open(os.path.join(ROOT, "frontend", "detection", "ai-model.js"), "w") as f:
        f.write(head + "export const AI_MODEL = " + json.dumps(dict(version="2026-12-02-uco" if USE_UCO else "2026-11-30-aug", p_limits=P_LIMITS, novelty_limits=NOVELTY_LIMITS, exercises=model), separators=(",", ":")) + ";\n")
    json.dump(report, open(os.path.join(HERE, "report.json"), "w"), indent=1)
    json.dump(expected, open(os.path.join(HERE, "expected_scores.json"), "w"), separators=(",", ":"))
    print("person spread:", report["person_spread"]); print("exported", len(model), "exercises")
