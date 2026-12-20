"""CS489 load test: sends many /predict requests to the load balancer and prints, every 30 s,
the request rate, latency, which instances answered, and the Auto Scaling group size.
Usage:  python3 loadtest.py http://<alb-dns> [minutes=10] [threads=48]"""
import collections, json, subprocess, sys, threading, time, urllib.request

URL = sys.argv[1].rstrip("/") + "/predict"
MINUTES = float(sys.argv[2]) if len(sys.argv) > 2 else 10
THREADS = int(sys.argv[3]) if len(sys.argv) > 3 else 48
E = [0, 0, 2, 5, 9, 14, 22, 35]
BODY = json.dumps({"days": [{"smart_5_raw": [0, 0, 0, 8, 8, 16, 24, 48][i], "smart_187_raw": E[i],
                             "smart_197_raw": [0, 0, 8, 8, 16, 24, 40, 64][i], "smart_198_raw": [0, 0, 8, 8, 16, 24, 40, 64][i],
                             "smart_9_raw": 40000 + 24 * i, "smart_194_raw": 28} for i in range(8)]}).encode()
stop = time.time() + MINUTES * 60
lock = threading.Lock()
ok = err = 0
lat = []
servers = collections.Counter()


def worker():
    global ok, err
    while time.time() < stop:
        t = time.time()
        try:
            r = json.load(urllib.request.urlopen(urllib.request.Request(
                URL, data=BODY, headers={"Content-Type": "application/json"}), timeout=10))
            with lock:
                ok += 1
                lat.append(time.time() - t)
                sb = r.get("served_by", {})
                servers[f'{sb.get("id", "?")} ({sb.get("az", "?")})'] += 1
        except Exception:
            with lock:
                err += 1


def asg():
    try:
        out = subprocess.run(["aws", "autoscaling", "describe-auto-scaling-groups", "--auto-scaling-group-names",
                              "cs489-dfp-asg", "--query",
                              "AutoScalingGroups[0].[DesiredCapacity,length(Instances[?LifecycleState=='InService'])]",
                              "--output", "text"], capture_output=True, text=True, timeout=20).stdout.split()
        return f"desired={out[0]} in-service={out[1]}"
    except Exception:
        return "asg=?"


print(f"Load test: {THREADS} threads for {MINUTES} min against {URL}")
for _ in range(THREADS):
    threading.Thread(target=worker, daemon=True).start()
start = last_t = time.time()
last_ok = 0
while time.time() < stop:
    time.sleep(30)
    with lock:
        n, e, l, s = ok, err, sorted(lat[-2000:]), dict(servers)
        servers.clear()
    rate = (n - last_ok) / (time.time() - last_t)
    last_ok, last_t = n, time.time()
    p50 = l[len(l) // 2] * 1000 if l else 0
    print(f"[{int(time.time() - start):4d}s] {rate:6.1f} req/s  p50 {p50:5.0f} ms  errors {e}  {asg()}")
    print("        answered by: " + ", ".join(f"{k}: {v}" for k, v in sorted(s.items())))
print(f"Done: {ok} requests, {err} errors. The Auto Scaling group scales back in after about 15 minutes of low load.")
