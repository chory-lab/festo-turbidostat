"""
Plot OD and growth rate time series from a turbidostat experiment database.

Usage:
    python plot_simulation.py                        # latest DB in local/
    python plot_simulation.py local/experiment_X.db  # specific DB
"""

import glob
import os
import sqlite3
import sys

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.cm as cm
import numpy as np


def find_latest_db():
    dbs = sorted(glob.glob("local/experiment_*.db"))
    if not dbs:
        raise FileNotFoundError("No experiment DB found in local/")
    return dbs[-1]


def load_data(db_path: str):
    conn = sqlite3.connect(db_path)
    rows = conn.execute(
        "SELECT plate_id, well, timestamp, od_estimate, k_estimate, replacement_vol FROM turbidostat ORDER BY timestamp"
    ).fetchall()
    conn.close()

    series = {}
    for plate_id, well, ts, od, k, vol in rows:
        key = (plate_id, well)
        if key not in series:
            series[key] = {"timestamps": [], "od": [], "k": [], "vol": []}
        series[key]["timestamps"].append(ts)
        series[key]["od"].append(od)
        series[key]["k"].append(k)
        series[key]["vol"].append(vol)

    return series


def plot(db_path: str):
    series = load_data(db_path)
    keys = sorted(series.keys())

    colors = cm.tab20(np.linspace(0, 1, min(len(keys), 20)))

    fig, (ax_od, ax_k, ax_vol) = plt.subplots(3, 1, figsize=(14, 10), sharex=True)
    fig.suptitle(os.path.basename(db_path), fontsize=13)

    for i, (plate_id, well) in enumerate(keys):
        s = series[(plate_id, well)]
        color = colors[i % len(colors)]
        x = range(len(s["timestamps"]))
        ax_od.plot(x, s["od"],  color=color, alpha=0.5, linewidth=0.8)
        ax_k.plot(x,  s["k"],   color=color, alpha=0.5, linewidth=0.8)
        ax_vol.plot(x, s["vol"], color=color, alpha=0.5, linewidth=0.8)

    ax_od.axhline(0.8, color='black', linestyle='--', linewidth=1.2, label='setpoint (0.8)')
    ax_od.set_ylabel("OD estimate")
    ax_od.legend(loc="upper left", fontsize=8)

    ax_k.set_ylabel("k estimate (1/hr)")

    ax_vol.set_ylabel("Replacement vol (µL)")
    ax_vol.set_xlabel("Cycle")

    plt.tight_layout()
    out_path = db_path.replace(".db", "_plot.png")
    plt.savefig(out_path, dpi=150)
    print(f"Saved: {out_path}")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        db_path = os.path.abspath(sys.argv[1])
    else:
        db_path = find_latest_db()

    print(f"Plotting: {db_path}")
    plot(db_path)
