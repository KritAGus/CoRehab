"""Can UCO's own 2-5 scores be learned from the rep features? Cross-validated by person (a person is never in both train and test)."""
import os, sys, json, warnings
import numpy as np
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.model_selection import GroupKFold
HERE = os.path.dirname(os.path.abspath(__file__)); AI = os.path.dirname(HERE); sys.path.insert(0, HERE); sys.path.insert(0, AI)
from ai_model import load, GoodRep
from uco import load_uco, MATCHED
warnings.filterwarnings("ignore")
limits = json.load(open(os.path.join(AI, "limits.json")))
team = load(os.path.join(os.path.dirname(AI), "reference"), limits); uco = load_uco(os.path.join(HERE, "reps"))
out = {}
for ex in MATCHED:
    rows = uco[ex]; cols = [c for c in team[ex]["cols"] if c in rows[0]["raw"]]
    g = GoodRep().fit(ex, cols, rows)
    X = np.array([g.features(r["raw"], r["c"]) for r in rows]); X = np.where(np.isfinite(X), X, np.nanmedian(X, axis=0))
    y = np.array([r["score"] for r in rows]); grp = np.array([r["person"] for r in rows])
    pred = np.zeros(len(y)); base = np.zeros(len(y))
    for tr, te in GroupKFold(5).split(X, y, grp):
        pred[te] = GradientBoostingRegressor(n_estimators=80, max_depth=2, learning_rate=0.1, subsample=0.8, random_state=0).fit(X[tr], y[tr]).predict(X[te])
        base[te] = y[tr].mean()
    counts = {int(s): int((y == s).sum()) for s in sorted(set(y))}
    out[ex] = dict(reps=len(y), scores=counts, mae_model=round(float(np.abs(pred - y).mean()), 3), mae_always_average=round(float(np.abs(base - y).mean()), 3),
                   r=round(float(np.corrcoef(pred, y)[0, 1]), 2), exact_after_rounding=f"{int((np.round(pred) == y).sum())} of {len(y)}",
                   exact_if_always_most_common=f"{max(counts.values())} of {len(y)}")
    print(ex, out[ex])
json.dump(out, open(os.path.join(HERE, "score_test.json"), "w"), indent=1)
