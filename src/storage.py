"""Small helper so every script can read/write either S3 (s3://bucket/key) or a local path."""
import os
import boto3

_s3 = None


def s3():
    global _s3
    if _s3 is None:
        _s3 = boto3.client("s3")
    return _s3


def is_s3(path):
    return path.startswith("s3://")


def split_s3(path):
    bucket, _, key = path[5:].partition("/")
    return bucket, key


def join(base, *parts):
    base = base.rstrip("/")
    return "/".join([base] + [p.strip("/") for p in parts])


def download(src, local_path):
    """Copy src (s3 or local) to local_path. Returns local_path."""
    os.makedirs(os.path.dirname(local_path) or ".", exist_ok=True)
    if is_s3(src):
        b, k = split_s3(src)
        s3().download_file(b, k, local_path)
    elif os.path.abspath(src) != os.path.abspath(local_path):
        import shutil
        shutil.copy(src, local_path)
    return local_path


def upload(local_path, dst):
    if is_s3(dst):
        b, k = split_s3(dst)
        s3().upload_file(local_path, b, k)
    else:
        os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
        if os.path.abspath(local_path) != os.path.abspath(dst):
            import shutil
            shutil.copy(local_path, dst)


def list_files(prefix, suffix=""):
    if is_s3(prefix):
        b, k = split_s3(prefix)
        out, token = [], None
        while True:
            kw = dict(Bucket=b, Prefix=k.rstrip("/") + "/")
            if token:
                kw["ContinuationToken"] = token
            resp = s3().list_objects_v2(**kw)
            out += [f"s3://{b}/{o['Key']}" for o in resp.get("Contents", []) if o["Key"].endswith(suffix)]
            if not resp.get("IsTruncated"):
                return sorted(out)
            token = resp["NextContinuationToken"]
    return sorted(os.path.join(prefix, f) for f in os.listdir(prefix) if f.endswith(suffix))
