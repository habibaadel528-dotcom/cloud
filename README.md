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

## Serving stack on AWS (CloudFormation) — `aws/`

![Architecture](docs/architecture_v2.png)

The trained model is served by a load-balanced, auto-scaling API, created by one CloudFormation template.

| Path | What it is |
|---|---|
| `aws/cfn/stack.yaml` | CloudFormation template (38 resources): VPC 10.20.0.0/16 with public + private subnets in 2 AZs, internet gateway, NAT gateway, S3 gateway endpoint, chained security groups, versioned S3 bucket (SSE-S3, Block Public Access, TLS-only policy, lifecycle), launch template, Application Load Balancer, Auto Scaling group (t3.micro, min 2 / max 4, step scaling on CPU), Lambda fleet scoring with S3 trigger, CloudWatch dashboard, log groups and 4 alarms |
| `aws/app/` | Flask API (`app.py`), web page, trained model (`model_proposed.txt`, seed 42, threshold 0.9357), `Dockerfile` |
| `aws/lambda/fleet_scoring.py` | Lambda: scores every drive in a CSV uploaded to `input/`, writes `results/alerts/`, publishes `DrivesScored` / `DrivesAtRisk` |
| `aws/lambda/demo_fleet.csv` | 40 illustrative drives × 8 days (not dataset records) |
| `aws/deploy_all.sh` | One-command deploy for CloudShell (bundles everything above) |
| `aws/tools/loadtest.py`, `cleanup.sh`, `update_stack.sh` | Load test, delete everything, update the running stack |

### Run it (AWS Academy sandbox, us-east-1, CloudShell)

```bash
bash deploy_all.sh                       # ~6 min: stack, app bundle, health checks, Lambda test
python3 ~/cs489/tools/loadtest.py http://<alb-dns> 12 64    # shows scale-out 2 → 3
bash ~/cs489/tools/cleanup.sh            # empty the versioned bucket and delete the stack
```

Parameters: `CreateRoles=true` creates the least-privilege roles defined in the template; the sandbox denies `iam:CreateRole`, so `deploy_all.sh` passes `false` and uses `LabInstanceProfile` / `LabRole`. ECR and ECS are also denied in the sandbox, so the container image is defined (`Dockerfile`) but not deployed.

### Results of the 20 Dec 2026 run
- Stack created in ~3 min; both API servers healthy (us-east-1a, us-east-1b) after ~2 min.
- Lambda scored 40 drives in 0.63 s and flagged the 3 degrading ones.
- Load test (64 threads, ~500 req/s): requests split evenly across AZs; scale-out alarm at 00:23 UTC → desired capacity 2 → 3; 3 healthy targets.
