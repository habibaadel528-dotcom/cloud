# Synthetic data in Backblaze format, used ONLY to test that the code runs.
# Never report numbers produced from it.
# synthetic Backblaze-format data, ONLY for testing the code path
import numpy as np, pandas as pd, zipfile, io, sys
rng=np.random.default_rng(0)
out=sys.argv[1]
N=1500; models=["ST4000DM000"]*1200+["OTHER"]*300
serials=[f"Z{i:06d}" for i in range(N)]
fail_day={i:int(rng.integers(10,181)) for i in rng.choice(1200,60,replace=False)}
dates=pd.date_range("2022-01-01","2022-06-30")
cols=["date","serial_number","model","capacity_bytes","failure"]
ids=[1,3,4,5,7,9,10,12,183,184,187,188,189,190,192,193,194,197,198,199,240,241,242]
for q,(a,b) in {"data_Q1_2022":(0,90),"data_Q2_2022":(90,181)}.items():
    zf=zipfile.ZipFile(f"{out}/{q}.zip","w",zipfile.ZIP_DEFLATED)
    for d in range(a,b):
        rows=[]
        for i in range(N):
            fd=fail_day.get(i)
            if fd is not None and d>fd: continue
            r={"date":dates[d].date(),"serial_number":serials[i],"model":models[i],"capacity_bytes":4e12,"failure":int(fd==d)}
            deg=max(0,10-(fd-d)) if fd is not None else 0
            for k in ids:
                r[f"smart_{k}_normalized"]=100
                base=rng.poisson(0.2)
                if k in (5,187,197,198): base+=deg*rng.integers(0,4)
                if k==9: base=20000+d*24
                if k==183 and d%17==0 and i%7==0: base=np.nan
                r[f"smart_{k}_raw"]=base
            rows.append(r)
        if d==5: rows.append(rows[0])  # a duplicate
        zf.writestr(f"{q}/{dates[d].date()}.csv",pd.DataFrame(rows).to_csv(index=False))
    zf.close()
print("ok")
