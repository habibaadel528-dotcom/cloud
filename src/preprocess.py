"""Step 2 - Preprocessing (runs on EC2).

Reads the raw Backblaze quarterly ZIP files from S3 (raw/), keeps one disk model,
keeps a fixed list of SMART attributes, labels each daily record, and writes one
Parquet file back to S3 (processed/).

Label: y = 1 if the drive fails within the next HORIZON days (including today), else 0.
"""
import argparse
import json
import os
import time
import zipfile

import numpy as np
import pandas as pd

import storage

SMART_IDS = [1, 5, 7, 9, 183, 184, 187, 188, 189, 193, 194, 197, 198, 199, 240, 241, 242]
SMART_COLS = [f"smart_{i}_raw" for i in SMART_IDS]
BASE_COLS = ["date", "serial_number", "model", "failure"]


def read_zip(zip_path, model):
    frames = []
    with zipfile.ZipFile(zip_path) as z:
        names = sorted(n for n in z.namelist() if n.endswith(".csv") and "__MACOSX" not in n)
        for i, name in enumerate(names, 1):
            with z.open(name) as f:
                df = pd.read_csv(f, usecols=lambda c: c in BASE_COLS + SMART_COLS, low_memory=False)
            df = df[df["model"].str.strip() == model].drop(columns="model")
            num = [c for c in df.columns if c.startswith("smart_")]
            df[num] = df[num].astype("float32")
            frames.append(df)
            if i % 15 == 0 or i == len(names):
                print(f"  {os.path.basename(zip_path)}: {i}/{len(names)} daily files read", flush=True)
    return pd.concat(frames, ignore_index=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", required=True, help="s3://bucket/raw  (folder holding data_Qx_YYYY.zip)")
    ap.add_argument("--out", required=True, help="s3://bucket/processed")
    ap.add_argument("--model", default="ST4000DM000")
    ap.add_argument("--horizon", type=int, default=7)
    ap.add_argument("--workdir", default="/tmp/dfp")
    args = ap.parse_args()

    t0 = time.time()
    zips = storage.list_files(args.raw, ".zip")
    if not zips:
        raise SystemExit(f"No .zip files found under {args.raw}")
    frames = []
    for zp in zips:
        local = storage.download(zp, os.path.join(args.workdir, os.path.basename(zp)))
        print(f"Reading {zp}", flush=True)
        frames.append(read_zip(local, args.model))
    df = pd.concat(frames, ignore_index=True)
    n_raw = len(df)

    # ---- cleaning ----
    for c in SMART_COLS:  # attribute missing from this quarter's schema
        if c not in df.columns:
            df[c] = np.nan
    df["date"] = pd.to_datetime(df["date"])
    df = df.drop_duplicates(["serial_number", "date"])
    n_dupes = n_raw - len(df)
    df = df.sort_values(["serial_number", "date"]).reset_index(drop=True)

    # drop attributes that are entirely empty for this model
    empty = [c for c in SMART_COLS if df[c].isna().all()]
    smart_cols = [c for c in SMART_COLS if c not in empty]
    missing_before = int(df[smart_cols].isna().sum().sum())
    # missing values: carry the drive's last known value forward, then 0
    df[smart_cols] = df.groupby("serial_number")[smart_cols].ffill().fillna(0)
    df[smart_cols] = df[smart_cols].astype("float32")

    # ---- labelling ----
    fail_date = df.loc[df["failure"] == 1].groupby("serial_number")["date"].min()
    df["fail_date"] = df["serial_number"].map(fail_date)
    days_left = (df["fail_date"] - df["date"]).dt.days
    df["y"] = ((days_left >= 0) & (days_left < args.horizon)).astype("int8")
    # records after a drive's failure date (rare re-appearances) are removed
    df = df[~(days_left < 0)].copy()
    df["failure"] = df["failure"].astype("int8")

    keep = ["date", "serial_number", "failure", "y", "fail_date"] + smart_cols
    df = df[keep]

    os.makedirs(args.workdir, exist_ok=True)
    local_out = os.path.join(args.workdir, "smart_clean.parquet")
    df.to_parquet(local_out, index=False)
    storage.upload(local_out, storage.join(args.out, "smart_clean.parquet"))

    summary = {
        "model": args.model,
        "horizon_days": args.horizon,
        "source_zips": [os.path.basename(z) for z in zips],
        "date_min": str(df["date"].min().date()),
        "date_max": str(df["date"].max().date()),
        "raw_rows_for_model": int(n_raw),
        "duplicates_removed": int(n_dupes),
        "rows": int(len(df)),
        "drives": int(df["serial_number"].nunique()),
        "failed_drives": int(df.loc[df["failure"] == 1, "serial_number"].nunique()),
        "positive_rows": int(df["y"].sum()),
        "negative_rows": int((df["y"] == 0).sum()),
        "imbalance_ratio_neg_per_pos": round(float((df["y"] == 0).sum() / max(df["y"].sum(), 1)), 1),
        "smart_attributes_used": smart_cols,
        "smart_attributes_dropped_all_empty": empty,
        "missing_values_filled": missing_before,
        "seconds": round(time.time() - t0, 1),
    }
    local_sum = os.path.join(args.workdir, "dataset_summary.json")
    with open(local_sum, "w") as f:
        json.dump(summary, f, indent=2)
    storage.upload(local_sum, storage.join(args.out, "dataset_summary.json"))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
