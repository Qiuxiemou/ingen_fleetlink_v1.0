"""Freeze hyperparameters on whole seeds before scoring the final test partition."""

import json

import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import precision_recall_fscore_support
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from app.services.link_predictor import FEATURES, MODEL, baseline, score
from experiments.harness import ROOT


def export(kind, model, threshold):
    data = {
        "kind": kind,
        "threshold": float(threshold),
        "horizon_s": 10,
        "features": FEATURES,
        "bias": 0.0,
    }
    if kind == "logistic":
        scaler, lr = model.steps[0][1], model.steps[1][1]
        weights = lr.coef_[0] / scaler.scale_
        data.update(
            weights=weights.tolist(),
            bias=float(lr.intercept_[0] - weights @ scaler.mean_),
        )
    elif kind in ("forest", "boost"):
        forest = kind == "forest"
        estimators = model.estimators_ if forest else model.estimators_[:, 0]
        if not forest:
            data["bias"] = float(
                np.log(model.init_.class_prior_[1] / model.init_.class_prior_[0])
            )
        data["scale"] = 1 / len(estimators) if forest else model.learning_rate
        data["trees"] = []
        for est in estimators:
            tree = est.tree_
            values = tree.value[:, 0, -1]
            if forest:
                values = values / tree.value[:, 0].sum(axis=1)
            data["trees"].append(
                [
                    [int(left), int(right), int(feature), float(cut), float(v)]
                    for left, right, feature, cut, v in zip(
                        tree.children_left,
                        tree.children_right,
                        tree.feature,
                        tree.threshold,
                        values,
                    )
                ]
            )
    return data


def evaluate(frame, pred):
    p, r, f, _ = precision_recall_fscore_support(
        frame.offline, pred, average="binary", zero_division=0
    )
    leads = frame.loc[pred & (frame.offline == 1)].groupby("trial").lead_s.max()
    return {
        "precision": round(float(p), 4),
        "recall": round(float(r), 4),
        "f1": round(float(f), 4),
        "events_warned": len(leads),
        "events_visible": frame.loc[frame.offline == 1, "trial"].nunique(),
        "median_first_lead_s": round(float(leads.median()), 2) if len(leads) else None,
    }


def train():
    df = pd.read_csv(ROOT / "windows.csv.gz")
    train = df[df.rep < 60]
    val = df[(df.rep >= 60) & (df.rep < 80)]
    test = df[df.rep >= 80]
    parts = [train, val, test]
    assert df.rep.nunique() == 100
    assert sum(f.trial.nunique() for f in parts) == df.trial.nunique()
    models = {
        "threshold": None,
        "logistic": make_pipeline(
            StandardScaler(), LogisticRegression(max_iter=500, random_state=17)
        ),
        "forest": RandomForestClassifier(
            n_estimators=36, max_depth=6, min_samples_leaf=20, random_state=17, n_jobs=2
        ),
        "boost": GradientBoostingClassifier(
            n_estimators=50, max_depth=3, min_samples_leaf=20, random_state=17
        ),
    }
    results = {
        "split": [
            {
                "rows": len(f),
                "positive": int(f.offline.sum()),
                "trials": f.trial.nunique(),
            }
            for f in parts
        ],
        "models": {},
    }
    frozen = {}
    for kind, model in models.items():
        if model is None:
            probs = np.array([baseline(x) for x in val[FEATURES].values])
            cuts = [0.5]
        else:
            model.fit(train[FEATURES].values, train.offline)
            probs = model.predict_proba(val[FEATURES].values)[:, 1]
            cuts = np.arange(0.05, 1, 0.05)
        f1, threshold = max(
            (evaluate(val, probs >= cut)["f1"], round(float(cut), 2)) for cut in cuts
        )
        frozen[kind] = export(kind, model, threshold)
        results["models"][kind] = {"validation_f1": f1, "threshold": threshold}
    best = max(models, key=lambda k: results["models"][k]["validation_f1"])
    results["selected"] = best
    for kind, model in models.items():
        X = test[FEATURES].values
        pred = np.array([score(frozen[kind], row) for row in X])
        if model is not None:
            np.testing.assert_allclose(pred, model.predict_proba(X)[:, 1], atol=1e-7)
        flagged = pred >= frozen[kind]["threshold"]
        results["models"][kind].update(evaluate(test, flagged))
        if kind == best:
            results["by_scenario"] = {}
            for prefix in ("fade", "sudden", "recovery", "d"):
                mask = test.trial.str.startswith(prefix)
                results["by_scenario"][prefix] = dict(
                    flagged=int(flagged[mask].sum()),
                    windows=int(mask.sum()),
                    **evaluate(test[mask], flagged[mask]),
                )
    MODEL.write_text(json.dumps(frozen[best], separators=(",", ":")) + "\n")
    (ROOT / "predictor.json").write_text(json.dumps(results, indent=2) + "\n")
    return results


if __name__ == "__main__":
    print(json.dumps(train(), indent=2))
