"""Temporal (time-series) features used by the proposed approach.

All features look only at the past of the same drive (no future leakage).
"""
import pandas as pd

# attributes that are known to change before a failure (counts of bad sectors, errors, ...)
TREND_IDS = [1, 5, 7, 183, 184, 187, 188, 189, 197, 198, 199]
WINDOW = 7


def add_temporal_features(df, smart_cols):
    """df must be sorted by serial_number, date. Returns (df, new_feature_names)."""
    trend_cols = [f"smart_{i}_raw" for i in TREND_IDS if f"smart_{i}_raw" in smart_cols]
    g = df.groupby("serial_number", sort=False)[trend_cols]
    new = {}
    roll = g.rolling(WINDOW, min_periods=1)
    mean = roll.mean().reset_index(level=0, drop=True)
    std = roll.std().reset_index(level=0, drop=True)
    lag1 = g.shift(1)
    lagw = g.shift(WINDOW)
    for c in trend_cols:
        new[f"{c}_diff1"] = df[c] - lag1[c]
        new[f"{c}_diff{WINDOW}"] = df[c] - lagw[c]
        new[f"{c}_mean{WINDOW}"] = mean[c]
        new[f"{c}_std{WINDOW}"] = std[c]
    feats = pd.DataFrame(new, index=df.index).fillna(0).astype("float32")
    return pd.concat([df, feats], axis=1), list(feats.columns)
