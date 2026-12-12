#!/usr/bin/env python3
"""Reject mismatched APK packages, release certificates, or Android runtime assets."""
from __future__ import annotations

import argparse
import os
import re
from pathlib import Path
import subprocess
import sys


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = Path.cwd()
    sys.path.insert(0, str(root / "tools/build_scripts"))
    from build_flutter_android import (
        ensure_android_signing,
        verify_android_release_signatures,
        verify_android_runtime_assets,
    )
    from android_native_pages import verify_apk

    sdk = Path(os.environ["ANDROID_HOME"])
    tools = sorted((sdk / "build-tools").glob("*/aapt2"), key=lambda p: tuple(int(n) for n in re.findall(r"\d+", p.parent.name)))
    if not tools:
        raise RuntimeError("Android aapt2 was not found")
    expected_signer = ensure_android_signing()
    expected = {"app-official.apk": "app.operit", "app-yunji.apk": "com.yunjing.companion"}
    if {p.name for p in args.output.glob("*.apk")} != set(expected):
        raise RuntimeError("Exactly the official and Yunji APKs must be present")
    for filename, package in expected.items():
        apk = args.output / filename
        actual = subprocess.check_output([str(tools[-1]), "dump", "packagename", str(apk)], text=True).strip()
        if actual != package:
            raise RuntimeError(f"{filename}: expected package {package}, got {actual}")
        verify_android_release_signatures(apk, expected_signer)
        verify_android_runtime_assets(apk, "arm64-v8a")
        verify_apk(apk)
        print(f"Verified {filename}: {package}, release certificate {expected_signer}, arm64 runtime and native page alignment", flush=True)


if __name__ == "__main__":
    main()
