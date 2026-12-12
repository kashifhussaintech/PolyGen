"""Verify paired and standard APK isolation without a physical phone."""
import sys
from pathlib import Path
from zipfile import ZipFile

from android_usb import PUBLIC


def check(path: Path, usb: bool):
    public_cert = PUBLIC.read_bytes()
    seen_cert = seen_url = False
    with ZipFile(path) as apk:
        for name in apk.namelist():
            data = apk.read(name)
            if b"PRIVATE KEY-----" in data:
                raise ValueError(f"Unexpected key in {name}")
            seen_cert |= public_cert in data
            seen_url |= b"https://127.0.0.1:8843/api" in data
        if seen_cert != usb or seen_url != usb or ("res/xml/usb_network.xml" in apk.namelist()) != usb:
            raise ValueError(f"Unexpected USB configuration in {path}")


if __name__ == "__main__":
    check(Path(sys.argv[1]), False)
    check(Path(sys.argv[2]), True)
    print("Standard and USB debug APK isolation passed")
