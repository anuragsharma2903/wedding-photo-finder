"""Download and unpack the InsightFace model pack (run at Docker build time).

Usage: python scripts/download_models.py [--pack buffalo_sc] [--dir /models]
"""
from __future__ import annotations

import argparse
import glob
import io
import os
import sys
import urllib.request
import zipfile

URL = "https://github.com/deepinsight/insightface/releases/download/v0.7/{pack}.zip"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", default=os.environ.get("MODEL_PACK", "buffalo_sc"))
    ap.add_argument("--dir", default=os.environ.get("MODEL_DIR", "/models"))
    args = ap.parse_args()

    target = os.path.join(args.dir, args.pack)
    if glob.glob(os.path.join(target, "**", "*.onnx"), recursive=True):
        print(f"models already present in {target}")
        return
    os.makedirs(target, exist_ok=True)
    url = URL.format(pack=args.pack)
    print(f"downloading {url}")
    with urllib.request.urlopen(url, timeout=300) as r:
        data = r.read()
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        zf.extractall(target)
    found = glob.glob(os.path.join(target, "**", "*.onnx"), recursive=True)
    if not found:
        sys.exit("no .onnx files found in the downloaded pack")
    for f in found:
        print(f"  {f} ({os.path.getsize(f) / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
