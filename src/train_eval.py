"""Step 3 - Baseline vs. proposed approach (runs on EC2).

Reads processed/smart_clean.parquet from S3, builds a time-based train/validation/test
split, trains every configuration with several random seeds, and writes metrics,
figures and models back to S3 (results/<run_id>/).

Configurations
  baseline          raw SMART, no imbalance handling, threshold 0.5
  ablation_thr      raw SMART, no imbalance handling, tuned threshold
  ablation_sampling raw SMART, negative undersampling, tuned threshold
  ablation_temporal raw + temporal features, no imbalance handling, tuned threshold
  proposed_weight   raw + temporal features, class weighting, tuned threshold
  proposed          raw + temporal features, negative undersampling, tuned threshold
"""
import argparse
import json
import os
import platform
import time
import urllib.request

import lightgbm as lgb
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import sklearn
from sklearn.metrics import (accuracy_score, average_precision_score, f1_score,
                             precision_recall_curve, precision_score, recall_score,
                             roc_auc_score)

import storage
from features import add_temporal_features

CONFIGS = {
    #  name              temporal  imbalance   tune_threshold
    "baseline":          (False,   "none",     False),
    "ablation_thr":      (False,   "none",     True),
    "ablation_sampling": (False,   "under",    True),
    "ablation_temporal": (True,    "none",     True),
    "proposed_weight":   (True,    "weight",   True),
    "proposed":          (True,    "under",    True),
}

LGB_PARAMS = dict(n_estimators=300, learning_rate=0.05, num_leaves=31,
                  min_child_samples=20, subsample=0.8, subsample_freq=1,
                  colsample_bytree=0.8, verbose=-1)


def instance_type():
    """EC2 instance type from the instance metadata service (IMDSv2); 'local' elsewhere."""
    try:
        req = urllib.request.Request("http://169.254.169.254/latest/api/token", method="PUT",
                                     headers={"X-aws-ec2-metadata-token-ttl-seconds": "60"})
        token = urllib.request.urlopen(req, timeout=1).read().decode()
        req = urllib.request.Request("http://169.254.169.254/latest/meta-data/instance-type",
                                     headers={"X-aws-ec2-metadata-token": token})
        return urllib.request.urlopen(req, timeout=1).read().decode()
    except Exception:
        return "local"


def time_split(df, train_frac, val_frac):
    days = np.sort(df["date"].unique())
    t_end = days[int(len(days) * train_frac) - 1]
    v_end = days[int(len(days) * (train_frac + val_frac)) - 1]
    tr = df["date"] <= t_end
    va = (df["date"] > t_end) & (df["date"] <= v_end)
    te = df["date"] > v_end
    return tr, va, te, pd.Timestamp(t_end), pd.Timestamp(v_end)


def undersample(X, y, ratio, seed):
    rng = np.random.default_rng(seed)
    pos = np.flatnonzero(y == 1)
    neg = np.flatnonzero(y == 0)
    k = min(len(neg), int(ratio * len(pos)))
    idx = np.concatenate([pos, rng.choice(neg, k, replace=False)])
    rng.shuffle(idx)
    return X.iloc[idx], y[idx]


def best_threshold(y_true, p):
    prec, rec, thr = precision_recall_curve(y_true, p)
    f1 = 2 * prec * rec / np.maximum(prec + rec, 1e-12)
    i = int(np.nanargmax(f1[:-1])) if len(thr) else 0
    return float(thr[i]) if len(thr) else 0.5


def drive_level(test_df, pred):
    """Failure detection rate, false alarm rate and lead time per drive (test period)."""
    d = test_df[["serial_number", "date", "y", "fail_date"]].copy()
    d["alarm"] = pred
    failed = d.loc[d["y"] == 1, "serial_number"].unique()
    healthy = np.setdiff1d(d["serial_number"].unique(), d.loc[d["fail_date"].notna(), "serial_number"].unique())
    hits = d[(d["y"] == 1) & (d["alarm"] == 1)]
    detected = hits["serial_number"].unique()
    first_alarm = hits.groupby("serial_number")[["date", "fail_date"]].min()
    lead = (first_alarm["fail_date"] - first_alarm["date"]).dt.days
    alarmed_healthy = d[(d["alarm"] == 1) & d["serial_number"].isin(healthy)]["serial_number"].nunique()
    return {
        "test_failed_drives": int(len(failed)),
        "test_healthy_drives": int(len(healthy)),
        "drive_FDR": float(len(detected) / max(len(failed), 1)),
        "drive_FAR": float(alarmed_healthy / max(len(healthy), 1)),
        "mean_lead_days": float(lead.mean()) if len(lead) else 0.0,
    }


def run_config(name, data, seed, args):
    temporal, imb, tune = CONFIGS[name]
    cols = data["raw_cols"] + (data["temp_cols"] if temporal else [])
    Xtr, ytr = data["Xtr"][cols], data["ytr"]
    params = dict(LGB_PARAMS, random_state=seed, n_jobs=args.threads)
    if imb == "under":
        Xtr, ytr = undersample(Xtr, ytr, args.neg_ratio, seed)
    elif imb == "weight":
        params["scale_pos_weight"] = float((ytr == 0).sum() / max((ytr == 1).sum(), 1))

    t0 = time.time()
    model = lgb.LGBMClassifier(**params).fit(Xtr, ytr)
    train_s = time.time() - t0

    thr = 0.5
    if tune:
        thr = best_threshold(data["yva"], model.predict_proba(data["Xva"][cols])[:, 1])

    t0 = time.time()
    p = model.predict_proba(data["Xte"][cols])[:, 1]
    infer_s = time.time() - t0
    pred = (p >= thr).astype(int)
    yte = data["yte"]
    tn = int(((pred == 0) & (yte == 0)).sum())
    fp = int(((pred == 1) & (yte == 0)).sum())
    m = {
        "config": name, "seed": seed, "threshold": thr,
        "train_rows": int(len(ytr)), "train_pos": int(ytr.sum()), "n_features": len(cols),
        "accuracy": accuracy_score(yte, pred),
        "precision": precision_score(yte, pred, zero_division=0),
        "recall": recall_score(yte, pred, zero_division=0),
        "f1": f1_score(yte, pred, zero_division=0),
        "fpr": fp / max(fp + tn, 1),
        "pr_auc": average_precision_score(yte, p),
        "roc_auc": roc_auc_score(yte, p),
        "train_seconds": train_s, "inference_seconds": infer_s,
    }
    m.update(drive_level(data["test_df"], pred))
    m["cost_usd"] = (train_s + infer_s) / 3600 * args.price_per_hour
    return m, model, p


def make_figures(summary, curves, model, cols, outdir):
    figs = []
    # Fig. 2: baseline vs proposed bar chart
    sel = summary.set_index("config").loc[["baseline", "proposed"]]
    metrics = ["recall", "precision", "f1", "pr_auc", "drive_FDR"]
    labels = ["Recall", "Precision", "F1", "PR-AUC", "Drive FDR"]
    x = np.arange(len(metrics))
    fig, ax = plt.subplots(figsize=(7, 3.6))
    for k, (cfg, color) in enumerate([("baseline", "#9aa5b1"), ("proposed", "#1f6feb")]):
        vals = [sel.loc[cfg, f"{mm}_mean"] for mm in metrics]
        errs = [sel.loc[cfg, f"{mm}_std"] for mm in metrics]
        bars = ax.bar(x + (k - 0.5) * 0.38, vals, 0.38, yerr=errs, capsize=3, label=cfg.capitalize(), color=color)
        ax.bar_label(bars, fmt="%.2f", fontsize=7, padding=2)
    ax.set_xticks(x, labels)
    ax.set_ylim(0, 1.15)
    ax.set_ylabel("Score (test set)")
    ax.legend(frameon=False, ncol=2, loc="upper center", bbox_to_anchor=(0.5, 1.13))
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    figs.append(("fig2_baseline_vs_proposed.png", fig))

    # Fig. 3: precision-recall curves
    fig, ax = plt.subplots(figsize=(5, 4))
    for cfg, (y, p) in curves.items():
        pr, rc, _ = precision_recall_curve(y, p)
        ax.plot(rc, pr, label=f"{cfg} (AP={average_precision_score(y, p):.3f})", lw=1.4)
    ax.set_xlabel("Recall")
    ax.set_ylabel("Precision")
    ax.legend(fontsize=7, frameon=False)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    figs.append(("fig3_pr_curves.png", fig))

    # Fig. 4: feature importance of the proposed model
    imp = pd.Series(model.booster_.feature_importance("gain"), index=cols).sort_values().tail(15)
    fig, ax = plt.subplots(figsize=(6, 4.5))
    ax.barh(imp.index, imp.values / imp.values.sum(), color="#1f6feb")
    ax.set_xlabel("Share of total gain")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    figs.append(("fig4_feature_importance.png", fig))

    paths = []
    for fname, fig in figs:
        path = os.path.join(outdir, fname)
        fig.savefig(path, dpi=200)
        plt.close(fig)
        paths.append(path)
    return paths


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, help="s3://bucket/processed/smart_clean.parquet")
    ap.add_argument("--out", required=True, help="s3://bucket/results")
    ap.add_argument("--seeds", default="42,7,123")
    ap.add_argument("--neg-ratio", type=float, default=20, help="negatives kept per positive (undersampling)")
    ap.add_argument("--train-frac", type=float, default=0.6)
    ap.add_argument("--val-frac", type=float, default=0.15)
    ap.add_argument("--threads", type=int, default=-1)
    ap.add_argument("--price-per-hour", type=float, default=0.0416, help="EC2 on-demand $/h (t3.medium us-east-1)")
    ap.add_argument("--configs", default=",".join(CONFIGS))
    ap.add_argument("--workdir", default="/tmp/dfp")
    args = ap.parse_args()

    run_id = time.strftime("run_%Y%m%d_%H%M%S")
    outdir = os.path.join(args.workdir, run_id)
    os.makedirs(outdir, exist_ok=True)
    t_all = time.time()

    local = storage.download(args.data, os.path.join(args.workdir, "smart_clean.parquet"))
    df = pd.read_parquet(local).sort_values(["serial_number", "date"]).reset_index(drop=True)
    raw_cols = [c for c in df.columns if c.startswith("smart_")]

    t0 = time.time()
    df, temp_cols = add_temporal_features(df, raw_cols)
    feat_s = time.time() - t0
    print(f"Temporal features: {len(temp_cols)} in {feat_s:.1f}s", flush=True)

    tr, va, te, t_end, v_end = time_split(df, args.train_frac, args.val_frac)
    all_cols = raw_cols + temp_cols
    data = dict(raw_cols=raw_cols, temp_cols=temp_cols,
                Xtr=df.loc[tr, all_cols], ytr=df.loc[tr, "y"].to_numpy(),
                Xva=df.loc[va, all_cols], yva=df.loc[va, "y"].to_numpy(),
                Xte=df.loc[te, all_cols], yte=df.loc[te, "y"].to_numpy(),
                test_df=df.loc[te])
    split_info = {
        "train": f"{df['date'].min().date()} .. {t_end.date()}",
        "validation": f"{(t_end + pd.Timedelta(days=1)).date()} .. {v_end.date()}",
        "test": f"{(v_end + pd.Timedelta(days=1)).date()} .. {df['date'].max().date()}",
        "rows": {"train": int(tr.sum()), "validation": int(va.sum()), "test": int(te.sum())},
        "positives": {"train": int(data["ytr"].sum()), "validation": int(data["yva"].sum()),
                      "test": int(data["yte"].sum())},
    }
    print(json.dumps(split_info, indent=2), flush=True)

    rows, curves, keep_model = [], {}, None
    seeds = [int(s) for s in args.seeds.split(",")]
    for name in args.configs.split(","):
        for seed in seeds:
            m, model, p = run_config(name, data, seed, args)
            rows.append(m)
            print(f"{name:18s} seed={seed:<4d} recall={m['recall']:.3f} prec={m['precision']:.3f} "
                  f"f1={m['f1']:.3f} pr_auc={m['pr_auc']:.3f} fpr={m['fpr']:.5f} "
                  f"FDR={m['drive_FDR']:.3f} FAR={m['drive_FAR']:.4f} train={m['train_seconds']:.1f}s", flush=True)
            if seed == seeds[0]:
                curves[name] = (data["yte"], p)
                model.booster_.save_model(os.path.join(outdir, f"model_{name}.txt"))
                if name == "proposed":
                    keep_model = model

    res = pd.DataFrame(rows)
    res.to_csv(os.path.join(outdir, "results_all_runs.csv"), index=False)
    num = [c for c in res.columns if c not in ("config", "seed")]
    summary = res.groupby("config", sort=False)[num].agg(["mean", "std"])
    summary.columns = [f"{a}_{b}" for a, b in summary.columns]
    summary = summary.reset_index()
    summary.to_csv(os.path.join(outdir, "results_summary.csv"), index=False)

    figs = []
    if keep_model is not None and "baseline" in curves:
        figs = make_figures(summary, {k: v for k, v in curves.items() if k in ("baseline", "ablation_thr", "proposed_weight", "proposed")},
                            keep_model, raw_cols + temp_cols, outdir)

    meta = {
        "run_id": run_id, "instance_type": instance_type(), "cpu_count": os.cpu_count(),
        "python": platform.python_version(), "lightgbm": lgb.__version__, "pandas": pd.__version__,
        "scikit_learn": sklearn.__version__, "numpy": np.__version__,
        "seeds": seeds, "neg_ratio": args.neg_ratio, "lgb_params": LGB_PARAMS,
        "price_per_hour_usd": args.price_per_hour, "split": split_info,
        "n_raw_features": len(raw_cols), "n_temporal_features": len(temp_cols),
        "feature_engineering_seconds": feat_s, "total_seconds": time.time() - t_all,
    }
    with open(os.path.join(outdir, "run_metadata.json"), "w") as f:
        json.dump(meta, f, indent=2, default=str)

    dest = storage.join(args.out, run_id)
    for fname in sorted(os.listdir(outdir)):
        storage.upload(os.path.join(outdir, fname), storage.join(dest, fname))

    cols = ["config", "accuracy_mean", "precision_mean", "recall_mean", "f1_mean", "pr_auc_mean",
            "fpr_mean", "drive_FDR_mean", "drive_FAR_mean", "mean_lead_days_mean", "train_seconds_mean", "cost_usd_mean"]
    pd.set_option("display.width", 200)
    print("\n=== SUMMARY (mean over seeds) ===")
    print(summary[cols].round(4).to_string(index=False))
    print(f"\nAll outputs uploaded to {dest}")


if __name__ == "__main__":
    main()
