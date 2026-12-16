#!/bin/bash
# Run once on a fresh Amazon Linux 2023 EC2 instance.
set -euo pipefail
sudo dnf install -y python3-pip libgomp unzip git time
python3 -m pip install --user -r "$(dirname "$0")/../requirements.txt"
python3 -c "import lightgbm, pandas, pyarrow, boto3; print('Python packages OK - lightgbm', lightgbm.__version__)"
aws --version
aws sts get-caller-identity || echo "!! No AWS credentials on this instance - see README step 3"
