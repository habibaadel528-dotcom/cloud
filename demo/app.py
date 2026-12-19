"""CS489 demo: disk failure prediction API (proposed LightGBM model, seed 42).

GET  /          web page to try the model
GET  /health    status + model info
POST /predict   {"days": [ {smart_5_raw: .., ...}, ... ]}  oldest -> newest, 1..8 days
"""
import json
import math
import os
import time

import lightgbm as lgb
import numpy as np
from flask import Flask, jsonify, request, send_from_directory

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL = lgb.Booster(model_file=os.path.join(HERE, "model_proposed.txt"))
FEATURES = MODEL.feature_name()
RAW = [f for f in FEATURES if f.endswith("_raw")]
TREND = [f"smart_{i}_raw" for i in (1, 5, 7, 183, 184, 187, 188, 189, 197, 198, 199)]
THRESHOLD = 0.9357  # tuned on the validation period for this model (seed 42)
WINDOW = 7
STARTED = time.time()

app = Flask(__name__)
if __name__ != "__main__":  # under gunicorn: send app logs to gunicorn's log file
    import logging
    gl = logging.getLogger("gunicorn.error")
    app.logger.handlers = gl.handlers
    app.logger.setLevel(logging.INFO)


def build_features(days):
    """Same features as src/features.py, for one drive; days are oldest -> newest."""
    if not days or len(days) > 30:
        raise ValueError("send between 1 and 30 days")
    series = {c: [float(d.get(c, 0) or 0) for d in days] for c in RAW}
    x = {c: series[c][-1] for c in RAW}
    for c in TREND:
        s = series[c]
        last = s[-WINDOW:]
        x[f"{c}_diff1"] = s[-1] - s[-2] if len(s) >= 2 else 0.0
        x[f"{c}_diff{WINDOW}"] = s[-1] - s[-1 - WINDOW] if len(s) > WINDOW else 0.0
        x[f"{c}_mean{WINDOW}"] = float(np.mean(last))
        x[f"{c}_std{WINDOW}"] = float(np.std(last, ddof=1)) if len(last) > 1 else 0.0
    return np.array([[x[f] for f in FEATURES]], dtype="float32")


@app.get("/health")
def health():
    return jsonify(status="ok", model="LightGBM proposed (temporal + undersampling)",
                   n_features=len(FEATURES), threshold=THRESHOLD, horizon_days=7,
                   uptime_s=round(time.time() - STARTED))


@app.post("/predict")
def predict():
    t0 = time.time()
    try:
        body = request.get_json(force=True)
        X = build_features(body["days"])
    except Exception as e:  # bad input -> 400
        return jsonify(error=str(e)), 400
    p = float(MODEL.predict(X)[0])
    app.logger.info("predict days=%d p=%.4f", len(body["days"]), p)
    return jsonify(failure_probability=round(p, 4), threshold=THRESHOLD,
                   alarm=p >= THRESHOLD, horizon_days=7, days_used=len(body["days"]),
                   latency_ms=round((time.time() - t0) * 1000, 1))


@app.get("/")
def index():
    return send_from_directory(HERE, "index.html")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 80)))
