"""Provision a PC-specific HTTPS endpoint for the separate PolyGen USB debug app."""
import argparse
import datetime as dt
import hashlib
import ipaddress
import os
from pathlib import Path
import shutil
import subprocess
import sys

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

ROOT = Path(__file__).resolve().parents[1]
FRONT = ROOT / "frontend"
ANDROID = FRONT / "android"
PUBLIC = ANDROID / "app/src/usb/res/raw/usb_host.pem"
HOME = Path(os.getenv("LOCALAPPDATA", Path.home())) / "PolyGen" / "usb"
PORT = 8843


def identity(folder: Path, resource: Path):
    """Only the public certificate may enter the Android resources."""
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    key_path = folder / "host.key"
    cert_path = folder / "host.pem"
    now = dt.datetime.now(dt.timezone.utc)
    if key_path.exists():
        key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
    else:
        key = ec.generate_private_key(ec.SECP256R1())
        with os.fdopen(os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
            out.write(key.private_bytes(serialization.Encoding.PEM,
                                        serialization.PrivateFormat.PKCS8,
                                        serialization.NoEncryption()))
    cert = x509.load_pem_x509_certificate(cert_path.read_bytes()) if cert_path.exists() else None
    if (not cert or cert.not_valid_after_utc < now + dt.timedelta(days=7)
            or cert.public_key() != key.public_key()):
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "PolyGen USB")])
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
                .public_key(key.public_key()).serial_number(x509.random_serial_number())
                .not_valid_before(now - dt.timedelta(minutes=5)).not_valid_after(now + dt.timedelta(days=365))
                .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
                .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False)
                .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False)
                .sign(key, hashes.SHA256()))
        cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    resource.parent.mkdir(parents=True, exist_ok=True)
    resource.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return cert_path, key_path


def build():
    env = dict(os.environ, VITE_POLYGEN_USB="1")
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        raise SystemExit("Install Node.js 24 with npm.")
    subprocess.run([npm, "ci"], cwd=FRONT, check=True)
    subprocess.run([npm, "run", "cap:sync"], env=env, cwd=FRONT, check=True)
    wrapper = ANDROID / ("gradlew.bat" if os.name == "nt" else "gradlew")
    subprocess.run([str(wrapper), "-PpolygenUsb", "-Pandroid.builder.sdkDownload=false",
                    ":app:assembleDebug"], cwd=ANDROID, check=True)
    return ANDROID / "app/build/outputs/apk/debug/app-debug.apk"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rebuild", action="store_true", help="Rebuild and install after code changes")
    parser.add_argument("--prepare", action="store_true", help="Prepare the debug certificate without a device")
    args = parser.parse_args()
    cert, key = identity(HOME, PUBLIC)
    if args.prepare:
        return
    adb = shutil.which("adb")
    if not adb:
        raise SystemExit("Add Android SDK platform-tools to PATH.")
    # -d selects one USB device and refuses ambiguous or wireless targets.
    def device(*args, check=True):
        return subprocess.run([adb, "-d", *args], check=check, capture_output=True, text=True).stdout.strip()
    if device("get-state", check=False) != "device":
        raise SystemExit("Connect one phone over USB and approve debugging on the phone.")
    os.chdir(ROOT / "backend")
    sys.path.insert(0, str(Path.cwd()))
    os.environ["POLYGEN_CORS_ORIGINS"] = "https://localhost"
    from app import owner
    import uvicorn
    with owner.auth._connection() as db:
        owner.schema(db)
        enrolled = db.execute("SELECT 1 FROM pg_owner").fetchone()
    if not enrolled:
        owner.setup()
    marker = HOME / "installed.txt"
    fingerprint = hashlib.sha256(cert.read_bytes()).hexdigest()
    package = "com.polygen.studio.usb"
    if (args.rebuild or not marker.exists() or marker.read_text() != fingerprint
            or not device("shell", "pm", "path", package, check=False).startswith("package:")):
        apk = build()
        subprocess.run([adb, "-d", "install", "-r", str(apk)], check=True)
        marker.write_text(fingerprint)
    port = f"tcp:{PORT}"
    subprocess.run([adb, "-d", "reverse", "--no-rebind", port, port], check=True)
    try:
        print("Open PolyGen USB on your phone. Press Ctrl+C to stop.")
        uvicorn.run("app.main:app", host="127.0.0.1", port=PORT, proxy_headers=False,
                    ssl_keyfile=str(key), ssl_certfile=str(cert), access_log=False)
    finally:
        device("reverse", "--remove", port, check=False)


if __name__ == "__main__":
    main()
