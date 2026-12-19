# Live demo: disk failure prediction API

Serves the proposed LightGBM model (`model_proposed.txt`, seed 42, threshold 0.9357) as a small web API on Amazon EC2.

| File | What it is |
|---|---|
| `app.py` | Flask app: `GET /` web page, `POST /predict`, `GET /health` |
| `index.html` | The web page (8 days of SMART values, 3 example drives) |
| `model_proposed.txt` | Trained model from run_20261216_170013 |
| `requirements-demo.txt` | flask, gunicorn, lightgbm, numpy |
| `ud_demo.sh` | EC2 user-data: installs packages, starts gunicorn (systemd) and the CloudWatch agent |
| `deploy_demo.sh` | One-command deployment from AWS CloudShell (bundles the files above) |

## Deploy (AWS CloudShell, us-east-1)

```bash
bash deploy_demo.sh
```

Creates an encrypted S3 bucket (Block Public Access), a security group with TCP 80 only, an EC2 t3.micro with the
`LabInstanceProfile` role and IMDSv2 required, and a CloudWatch alarm (CPU > 70%). Prints the URL when `/health` answers.

## Run locally

```bash
pip install -r requirements-demo.txt
PORT=8080 python app.py   # then open http://localhost:8080
```

## Call the API

```bash
curl -X POST http://<host>/predict -H "Content-Type: application/json" \
  -d '{"days":[{"smart_187_raw":0},{"smart_187_raw":35,"smart_5_raw":48,"smart_197_raw":64,"smart_198_raw":64}]}'
```

The three example drives on the page are illustrative inputs, not records from the dataset.

## Remove

```bash
source ~/demo_env
aws ec2 terminate-instances --instance-ids $IID
aws cloudwatch delete-alarms --alarm-names dfp-demo-high-cpu
```
