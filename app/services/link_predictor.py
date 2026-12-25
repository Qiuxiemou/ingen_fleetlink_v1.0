"""Read-only advisory scorer. Model data is plain JSON, never executable pickle."""

import json
import math
import struct
from functools import lru_cache
from pathlib import Path

FEATURES = [
    "rtt_ms",
    "trend_ms",
    "jitter_ms",
    "miss_rate",
    "age_s",
    "gap_max_s",
    "gap_mean_s",
    "buffer_depth",
]
MODEL = Path(__file__).with_name("risk.json")


def baseline(x: list[float]) -> bool:
    return x[4] >= 1.5 or x[0] > 500


def score(model: dict, x: list[float]) -> float:
    kind = model["kind"]
    if kind == "threshold":
        return float(baseline(x))
    z = model["bias"]
    if kind == "logistic":
        z += sum(a * b for a, b in zip(x, model["weights"], strict=True))
    else:
        # sklearn evaluates tree splits on float32 inputs.
        values = struct.unpack("8f", struct.pack("8f", *x))
        for tree in model["trees"]:
            index = 0
            while tree[index][0] >= 0:
                left, right, feature, threshold, _ = tree[index]
                index = left if values[feature] <= threshold else right
            z += model["scale"] * tree[index][-1]
        if kind == "forest":
            return z
    return 1 / (1 + math.exp(-max(-700, min(z, 700))))


@lru_cache(maxsize=1)
def load_model() -> dict:
    model = json.loads(MODEL.read_text(encoding="utf8"))
    if model["features"] != FEATURES or model["horizon_s"] != 10:
        raise ValueError("Incompatible risk model")
    return model


def at_risk(values: list[float]) -> bool:
    model = load_model()
    return score(model, values) >= model["threshold"]
