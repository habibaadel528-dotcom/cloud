"""Step 4 (optional) - Cloud performance: training time of the proposed model with 1, 2, 4 ... threads.

Run it on two instance sizes (e.g. t3.medium and t3.large) to fill Section VII-B.
"""
import argparse
import json
import os
import time

import lightgbm as lgb
import pandas as pd

import storage
from features import add_temporal_features
from train_eval import LGB_PARAMS, instance_type, time_split, undersample


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--repeats", type=int, default=2)
    ap.add_argument("--workdir", default="/tmp/dfp")
    args = ap.parse_args()

    local = storage.download(args.data, os.path.join(args.workdir, "smart_clean.parquet"))
    df = pd.read_parquet(local).sort_values(["serial_number", "date"]).reset_index(drop=True)
    raw = [c for c in df.columns if c.startswith("smart_")]
    df, temp = add_temporal_features(df, raw)
    tr, _, _, _, _ = time_split(df, 0.6, 0.15)
    X, y = df.loc[tr, raw + temp], df.loc[tr, "y"].to_numpy()
    Xs, ys = undersample(X, y, 20, 42)

    itype, rows = instance_type(), []
    threads = sorted({1, 2, os.cpu_count() or 1})
    for label, (XX, yy) in {"full_train_set": (X, y), "undersampled": (Xs, ys)}.items():
        for t in threads:
            times = []
            for r in range(args.repeats):
                t0 = time.time()
                lgb.LGBMClassifier(**dict(LGB_PARAMS, random_state=42, n_jobs=t)).fit(XX, yy)
                times.append(time.time() - t0)
            rows.append({"instance_type": itype, "train_set": label, "rows": len(yy), "threads": t,
                         "seconds_mean": sum(times) / len(times), "seconds_min": min(times)})
            print(rows[-1], flush=True)

    out_local = os.path.join(args.workdir, f"scaling_{itype}.csv")
    pd.DataFrame(rows).to_csv(out_local, index=False)
    storage.upload(out_local, storage.join(args.out, "scaling", os.path.basename(out_local)))
    print(json.dumps(rows, indent=2))


if __name__ == "__main__":
    main()
