"""CS489 fleet scoring: runs when a CSV of daily SMART values lands in s3://<bucket>/input/.
Scores every drive through the prediction API behind the load balancer, writes the
at-risk list to results/alerts/, and publishes DrivesScored / DrivesAtRisk to CloudWatch."""
import csv, io, json, os, time, urllib.parse, urllib.request
from collections import defaultdict
import boto3

s3 = boto3.client("s3")
cw = boto3.client("cloudwatch")
API = os.environ["API_URL"].rstrip("/") + "/predict"


def score(days):
    req = urllib.request.Request(API, data=json.dumps({"days": days}).encode(),
                                 headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=10))


def handler(event, context):
    rec = event["Records"][0]["s3"]
    bucket = rec["bucket"]["name"]
    key = urllib.parse.unquote_plus(rec["object"]["key"])
    rows = csv.DictReader(io.StringIO(s3.get_object(Bucket=bucket, Key=key)["Body"].read().decode()))
    drives = defaultdict(list)
    for r in rows:
        drives[r["serial_number"]].append(r)
    t0, out = time.time(), []
    for serial, rs in drives.items():
        rs.sort(key=lambda r: r["date"])
        days = [{k: float(v) for k, v in r.items() if k.startswith("smart_") and v != ""} for r in rs[-8:]]
        res = score(days)
        out.append({"serial_number": serial, "last_date": rs[-1]["date"],
                    "failure_probability": res["failure_probability"], "alarm": res["alarm"],
                    "served_by": res.get("served_by", {}).get("id")})
    out.sort(key=lambda d: -d["failure_probability"])
    risky = [d for d in out if d["alarm"]]
    name = key.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    report = {"source": f"s3://{bucket}/{key}", "drives_scored": len(out), "drives_at_risk": len(risky),
              "seconds": round(time.time() - t0, 2), "at_risk": risky, "all": out}
    s3.put_object(Bucket=bucket, Key=f"results/alerts/{name}-alerts.json",
                  Body=json.dumps(report, indent=2).encode(), ContentType="application/json")
    cw.put_metric_data(Namespace="CS489/DFP", MetricData=[
        {"MetricName": "DrivesScored", "Value": len(out), "Unit": "Count"},
        {"MetricName": "DrivesAtRisk", "Value": len(risky), "Unit": "Count"}])
    print(json.dumps({k: report[k] for k in ("source", "drives_scored", "drives_at_risk", "seconds")}))
    return {"drives_scored": len(out), "drives_at_risk": len(risky)}
