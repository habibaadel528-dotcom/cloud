#!/bin/bash
# Step 1 - Data ingestion: download Backblaze quarterly ZIPs and store them unchanged in S3 (raw/).
# Usage: ./scripts/02_ingest.sh <bucket-name> [quarters...]
set -euo pipefail
BUCKET="$1"; shift || true
QUARTERS=${@:-"Q1_2022 Q2_2022"}
TMP=/tmp/dfp/raw
mkdir -p "$TMP"
for Q in $QUARTERS; do
  F="data_${Q}.zip"
  echo ">> Downloading $F from Backblaze"
  curl -fL --retry 3 -o "$TMP/$F" "https://f001.backblazeb2.com/file/Backblaze-Hard-Drive-Data/$F"
  echo ">> Uploading $F to s3://$BUCKET/raw/"
  aws s3 cp "$TMP/$F" "s3://$BUCKET/raw/$F"
  rm -f "$TMP/$F"
done
aws s3 ls "s3://$BUCKET/raw/" --human-readable
