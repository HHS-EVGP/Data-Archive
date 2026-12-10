# This program graphs how the battery and laps held up over a race, and opens the graphs in the browser
# Requires pandas, numpy and plotly via pip
# Run from the repo root: env/bin/python tools/efficiency_analysis.py

import sqlite3
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

# (name, database) of each race to graph
RACES = [
    ("DC", "2025-26/Car_050226_DCEVGP.sqlite"),
    ("Shenandoah", "2025-26/Car_051626_Shanendoah.sqlite"),
]
# Archive DBs use "main". Base station DBs have one table per car, like "blue_445" or "red_111"
TABLE = "main"

WINDOW = 30            # Seconds of data per open circuit voltage / resistance estimate
PEAK_PERCENTILE = 0.98 # "Peak" current of a lap, a little under the max so single spikes don't count

COLORS = ["#1f77b4", "#d62728", "#2ca02c", "#9467bd", "#ff7f0e"]


def load(path):
    # Open read-only so the archive can't be modified by accident
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    df = pd.read_sql_query(f"SELECT * FROM {TABLE}", con)
    con.close()

    # Base station DBs name the time column "timestamp"
    df = df.rename(columns={"timestamp": "time"}).sort_values("time")

    # Only keep the race, which is where the base station recorded laps
    lap_times = df.time[df.laps.notna()]
    df = df[df.time.between(lap_times.min(), lap_times.max())].reset_index(drop=True)

    # Seconds since the last row, ignoring gaps where the radio dropped out
    dt = df.time.diff().fillna(0)
    df["dt"] = dt.where(dt.between(0, 2), 0)

    df["Wh"] = df.voltage * df.current * df.dt / 3600
    df["Ah"] = df.current * df.dt / 3600
    df["Ah_used"] = df.Ah.cumsum()
    return df


def wh_per_ah(df):
    # Energy delivered by each amp hour of the battery, which is its average voltage
    bins = df.groupby(df.Ah_used.astype(int))
    curve = bins.Wh.sum() / bins.Ah.sum()
    curve.index = curve.index + 0.5  # Plot each bin at its middle
    return curve


def battery_estimate(df):
    # Use the car's own estimate if this DB has it (2026-27 firmware onwards)
    if "restVoltage" in df and df.restVoltage.notna().any():
        logged = df[df.restVoltage.notna() & df.resistance.notna()]
        return pd.DataFrame({"Ah_used": logged.Ah_used, "Voc": logged.restVoltage, "R": logged.resistance})

    # Otherwise fit voltage = Voc - R * current over short windows, the same way the car does
    rows = []
    for _, w in df[df.voltage > 5].groupby(df.time // WINDOW):
        # Need enough data, and enough change in current to see the voltage sag
        if len(w) < 40 or w.current.std() < 4:
            continue
        r2 = np.corrcoef(w.current, w.voltage)[0, 1] ** 2
        if r2 < 0.6:
            continue
        slope, voc = np.polyfit(w.current, w.voltage, 1)
        rows.append((w.Ah_used.mean(), voc, -slope))
    return pd.DataFrame(rows, columns=["Ah_used", "Voc", "R"])


def lap_table(df):
    laps = df[df.laps > 0].groupby("laps").agg(
        Wh=("Wh", "sum"),
        peak_current=("current", lambda c: c.quantile(PEAK_PERCENTILE)),
        first_mile=("miles", "first"),
        last_mile=("miles", "last"),
    )
    # Some laps are missed by the base station, so show the distance to spot double laps
    laps["miles"] = laps.last_mile - laps.first_mile
    return laps.reset_index()


fig = make_subplots(
    rows=3, cols=1,
    specs=[[{}], [{"secondary_y": True}], [{"secondary_y": True}]],
    subplot_titles=[
        "Energy delivered per amp hour as the race goes on",
        "Open circuit voltage (solid) and resistance (dotted)",
        "Energy (bars) and peak current (line) per lap",
    ],
    vertical_spacing=0.08,
)

for i, (name, path) in enumerate(RACES):
    color = COLORS[i % len(COLORS)]
    df = load(path)

    curve = wh_per_ah(df)
    fig.add_trace(go.Scatter(
        x=curve.index, y=curve.values, name=name, legendgroup=name,
        mode="lines+markers", line_color=color,
    ), row=1, col=1)

    batt = battery_estimate(df)
    fig.add_trace(go.Scatter(
        x=batt.Ah_used, y=batt.Voc, name=f"{name} Voc", legendgroup=name, showlegend=False,
        mode="lines+markers", line_color=color,
    ), row=2, col=1)
    fig.add_trace(go.Scatter(
        x=batt.Ah_used, y=batt.R, name=f"{name} R", legendgroup=name, showlegend=False,
        mode="lines+markers", line=dict(color=color, dash="dot"), marker_symbol="x",
    ), row=2, col=1, secondary_y=True)

    laps = lap_table(df)
    fig.add_trace(go.Bar(
        x=laps.laps, y=laps.Wh, name=f"{name} Wh", legendgroup=name, showlegend=False,
        marker_color=color, opacity=0.5, customdata=laps.miles,
        hovertemplate="Lap %{x}<br>%{y:.1f} Wh<br>%{customdata:.2f} miles",
    ), row=3, col=1)
    fig.add_trace(go.Scatter(
        x=laps.laps, y=laps.peak_current, name=f"{name} peak A", legendgroup=name, showlegend=False,
        mode="lines+markers", line_color=color,
    ), row=3, col=1, secondary_y=True)

fig.update_xaxes(title_text="Amp hours used", row=1, col=1)
fig.update_yaxes(title_text="Wh per Ah (V)", row=1, col=1)
fig.update_xaxes(title_text="Amp hours used", row=2, col=1)
fig.update_yaxes(title_text="Open circuit voltage (V)", row=2, col=1)
fig.update_yaxes(title_text="Resistance (ohm)", row=2, col=1, secondary_y=True)
fig.update_xaxes(title_text="Lap", row=3, col=1)
fig.update_yaxes(title_text="Wh", row=3, col=1)
fig.update_yaxes(title_text="Peak current (A)", row=3, col=1, secondary_y=True)
fig.update_layout(height=1500, barmode="group", title="Race efficiency")

fig.show()
