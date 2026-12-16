#!/bin/bash
# Steps 2-4: preprocessing -> baseline vs proposed experiments -> scaling test. Everything is read from and written to S3.
# Usage: ./scripts/03_run_all.sh <bucket-name> [price_per_hour_usd]
set -euo pipefail
BUCKET="$1"
PRICE="${2:-0.0832}"   # t3.large on-demand, us-east-1
cd "$(dirname "$0")/../src"
mkdir -p ../logs
STAMP=$(date +%Y%m%d_%H%M%S)

echo "== [1/3] Preprocessing =="
/usr/bin/time -v python3 preprocess.py --raw "s3://$BUCKET/raw" --out "s3://$BUCKET/processed" \
  2>&1 | tee "../logs/preprocess_$STAMP.log"

echo "== [2/3] Baseline vs proposed =="
/usr/bin/time -v python3 train_eval.py --data "s3://$BUCKET/processed/smart_clean.parquet" \
  --out "s3://$BUCKET/results" --price-per-hour "$PRICE" 2>&1 | tee "../logs/train_eval_$STAMP.log"

echo "== [3/3] Scaling test =="
python3 scaling.py --data "s3://$BUCKET/processed/smart_clean.parquet" --out "s3://$BUCKET/results" \
  2>&1 | tee "../logs/scaling_$STAMP.log"

aws s3 cp ../logs/ "s3://$BUCKET/logs/" --recursive
echo "Done. Results: s3://$BUCKET/results/   Logs: s3://$BUCKET/logs/"
