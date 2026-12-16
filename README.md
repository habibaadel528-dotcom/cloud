# Disk Failure Prediction in Cloud Data Centres Under Extreme Class Imbalance — CS489 Phase 2

Everything runs on AWS: data lives in **Amazon S3**, all processing and training run on **Amazon EC2**.

```
raw/        Backblaze quarterly ZIPs, unchanged            (scripts/02_ingest.sh)
processed/  smart_clean.parquet + dataset_summary.json     (src/preprocess.py)
results/    run_<timestamp>/ metrics, figures, models      (src/train_eval.py)
results/scaling/  training time vs. threads / instance     (src/scaling.py)
logs/       full console logs of every run
```

## Method
* **Data**: Backblaze Drive Stats Q1+Q2 2022, model ST4000DM000, 17 SMART raw attributes.
* **Label**: a daily record is positive if the drive fails within the next 7 days.
* **Split**: by time (no random split): first 60 % of days train, next 15 % validation, last 25 % test.
* **Baseline**: LightGBM on the current-day SMART values, no imbalance handling, threshold 0.5.
* **Proposed**: LightGBM + temporal features (diff over 1 and 7 days, 7-day mean and std of
  11 degradation attributes) + random undersampling of healthy records (20 negatives per positive)
  + decision threshold chosen on the validation set to maximise F1.
* **Ablations**: threshold only, undersampling only, temporal features only, class weighting instead of undersampling.
* **Metrics**: record-level precision, recall, F1, FPR, PR-AUC, ROC-AUC; drive-level failure
  detection rate (FDR), false alarm rate (FAR), lead time; training time and cost.
* **Reproducibility**: seeds 42, 7, 123 (mean ± std reported); library versions pinned in requirements.txt
  and saved in run_metadata.json.

## Run
```bash
git clone https://github.com/habibaadel528-dotcom/cloud.git && cd cloud
./scripts/01_setup_ec2.sh
./scripts/02_ingest.sh <bucket>
./scripts/03_run_all.sh <bucket> <ec2_price_per_hour>
```

## Notes from the AWS run (Phase 2 results)
* Ran on AWS Academy sandbox, region us-east-1, EC2 **t3.medium** (t3.large is blocked in the sandbox),
  Amazon Linux 2023, 30 GiB gp3, IAM instance profile `LabInstanceProfile` (no access keys).
* Amazon Linux 2023 mounts `/tmp` in RAM (~2 GB), too small for the 1 GB Backblaze ZIPs. Before step 3 run:
  `sudo mkdir -p /opt/dfp/work && sudo rm -rf /tmp/dfp && sudo ln -s /opt/dfp/work /tmp/dfp`
* A 6 GiB swap file was added because training peaks at about 3.6 GB RAM.
