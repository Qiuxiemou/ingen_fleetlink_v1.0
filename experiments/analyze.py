"""Aggregate experiments without treating failed runs as zero-second successes."""

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from experiments.harness import ROOT


def summarize():
    cfg = json.loads(Path("experiments/matrix.json").read_text())
    trials = pd.read_csv(ROOT / "trials.csv.gz")
    expected = len(cfg["sizes"]) * (
        len(cfg["one_way_ms"]) * len(cfg["loss_percent"]) + len(cfg["extra"])
    )
    assert trials.trial.is_unique and len(trials) == cfg["repeats"] * expected
    trials["completion"] = trials.completed / trials.fleet
    trials["mean_s"] = trials.total_s / trials.completed.where(trials.completed.gt(0))
    reference = trials.loc[trials.profile == "d0_p0", ["fleet", "seed", "mean_s"]]
    paired = trials.merge(
        reference.rename(columns={"mean_s": "clean_mean_s"}),
        on=["fleet", "seed"],
        how="left",
        validate="many_to_one",
    )
    assert paired.clean_mean_s.gt(0).all()
    paired["inflation"] = paired.mean_s / paired.clean_mean_s - 1
    paired.drop(columns=["rtt_ms"]).to_csv(
        ROOT / "paired.csv", index=False, float_format="%.6f", lineterminator="\n"
    )
    records = []
    for (profile, size), g in trials.groupby(["profile", "fleet"], sort=False):
        assert g.rep.nunique() == len(g) == cfg["repeats"]
        rtts = [v for r in g.rtt_ms for v in json.loads(r)]
        records.append(
            {
                "profile": profile,
                "fleet": size,
                "trials": len(g),
                "attempted": len(g) * size,
                "completion": g.completed.sum() / (len(g) * size),
                "mean_s": (
                    g.total_s.sum() / g.completed.sum() if g.completed.sum() else None
                ),
                "ack_count": len(rtts),
                "p50_ms": np.median(rtts) if rtts else None,
                "p95_ms": np.percentile(rtts, 95) if rtts else None,
                **{
                    k: g[k].sum()
                    for k in [
                        "deadman",
                        "expired",
                        "clock_rejects",
                        "reconnects",
                        "stale_s",
                        "violations",
                    ]
                },
            }
        )
    summary = pd.DataFrame(records)
    ref = summary[summary.profile == "d0_p0"].set_index("fleet").mean_s
    summary["inflation"] = summary.mean_s / summary.fleet.map(ref) - 1
    summary["acceptable"] = (summary.completion >= cfg["min_completion"]) & (
        summary.inflation <= cfg["max_inflation"]
    )
    summary.to_csv(ROOT / "qoe.csv", float_format="%.5f", index=False)
    colors = ["#006D77", "#D16C23", "#4F518C"]
    fig, ax = plt.subplots(1, 3, figsize=(9.3, 3.4), sharey=True, layout="constrained")
    for a, size in zip(ax, cfg["sizes"], strict=True):
        tab = summary[summary.fleet == size].set_index("profile")
        for loss, c, shape in zip(
            cfg["loss_percent"], colors, ["o", "s", "^"], strict=True
        ):
            a.plot(
                cfg["one_way_ms"],
                [
                    tab.loc[f"d{d}_p{loss}", "completion"] * 100
                    for d in cfg["one_way_ms"]
                ],
                marker=shape,
                label=f"{loss}% loss",
                color=c,
                lw=2,
            )
        a.set_title(f"{size} rover" + ("s" if size > 1 else ""))
        a.axhline(cfg["min_completion"] * 100, ls="--", color="#64748b", lw=1)
        a.set_xticks(cfg["one_way_ms"])
        a.set_xlabel("One-way delay (ms)")
        a.set_ylim(-5, 105)
        a.grid(axis="y", alpha=0.2)
        a.spines[["right", "top"]].set_visible(False)
    ax[0].set_ylabel("Laps completed (%)")
    ax[-1].legend(
        loc="upper right", fontsize=9, frameon=False, bbox_to_anchor=(1, 0.87)
    )
    fig.savefig(ROOT / "patrol.png", dpi=190)
    plt.close(fig)
    return summary


def budget(links, safety):
    previous = pd.read_csv("weekly/week-03/results/summary.csv").set_index("profile")
    data = json.loads(links.read_text())
    checks = json.loads(safety.read_text())
    commands = {c["profile"]["name"]: c for c in checks["profiles"]}
    rows = []
    for r in data["results"]:
        profile = r["profile"]["name"]
        c = commands[profile]
        rows.append(
            {
                "profile": profile,
                "samples": r["command_samples"],
                "week3_ms": previous.loc[profile, "p95_ms"],
                "week7_ms": r["command_rtt_p95_ms"],
                "detection_s": r["disconnect_detection_seconds"],
                "recovery_s": r["reconnect_seconds"],
                "same_session": r["same_session"],
                "deadman_lag_ms": max(c["deadman_lag_ms"], default=None),
                "commands": len(c["commands"]),
                "expired": c["expired_commands"],
                "late_starts": c["expired_execution_count"],
                "repeats": c["duplicate_execution_count"],
            }
        )
    df = pd.DataFrame(rows)
    assert len(df) == len(previous) == len(commands) and set(df.profile) == set(
        previous.index
    )
    df["delta_ms"] = df.week7_ms - df.week3_ms
    df.to_csv(ROOT / "budget.csv", index=False, float_format="%.3f")
    # Preserve actual observations but omit identity-bearing command journals.
    reduced = [
        {k: v for k, v in c.items() if k not in {"commands", "robot_journal"}}
        for c in commands.values()
    ]
    evidence = {
        "host": data["environment"],
        "command_checks": reduced,
        "focused": checks["focused"],
        "links": [
            {k: v for k, v in r.items() if k not in {"trace", "robots"}}
            for r in data["results"]
        ],
    }
    (ROOT / "evidence.json").write_text(json.dumps(evidence, indent=2) + "\n")


def load_table():
    rows = []
    for mode in ["serial", "after"]:
        for row in json.loads((ROOT / f"{mode}.json").read_text())["runs"]:
            rows.append(
                {k: v for k, v in row.items() if not isinstance(v, (dict, list))}
            )
    df = pd.DataFrame(rows)
    df.to_csv(ROOT / "capacity.csv", index=False)
    fig, axes = plt.subplots(1, 2, figsize=(9.4, 3.2), layout="constrained")
    for a, k, label in zip(
        axes,
        ["rows_s", "fanout_p95_ms"],
        ["Committed rows per second", "Console delivery p95 (ms)"],
        strict=True,
    ):
        for b, color, name in [
            (False, "#6B7280", "Serial"),
            (True, "#007973", "Batched"),
        ]:
            g = df[df.batch == b]
            pos = np.arange(len(g)) + (0.19 if b else -0.19)
            bars = a.bar(pos, g[k], 0.36, label=name, color=color)
            a.bar_label(bars, fmt="%.0f", padding=3)
            a.set_xticks(np.arange(len(g)), g["size"])
        a.set_xlabel("Concurrent rovers")
        a.spines[["right", "top"]].set_visible(False)
        a.set_ylim(0, 1.25 * df[k].max())
        a.set_title(label)
    axes[0].legend(frameon=False, loc="upper left")
    fig.savefig(ROOT / "load.png", dpi=190)
    plt.close(fig)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--links", type=Path)
    cli.add_argument("--safety", type=Path)
    args = cli.parse_args()
    if args.links and args.safety:
        budget(args.links, args.safety)
    print(summarize().to_string(index=False))
    load_table()
