"""Provision a PC-specific HTTPS endpoint for the separate PolyGen USB debug app."""
import argparse
import asyncio
import http.client
import json
import ssl
import time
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
    # Reuse the validated Windows dependencies while Vite may be running.
    suffix = ".cmd" if os.name == "nt" else ""
    if not all((FRONT / "node_modules/.bin" / (tool + suffix)).is_file()
               for tool in ("cap", "vite", "tsc")):
        subprocess.run([npm, "ci"], cwd=FRONT, check=True)
    subprocess.run([npm, "run", "cap:sync"], env=env, cwd=FRONT, check=True)
    wrapper = ANDROID / ("gradlew.bat" if os.name == "nt" else "gradlew")
    subprocess.run([str(wrapper), "-PpolygenUsb", "-Pandroid.builder.sdkDownload=false",
                    ":app:assembleDebug"], cwd=ANDROID, check=True)
    return ANDROID / "app/build/outputs/apk/debug/app-debug.apk"


PACKAGE = "com.polygen.studio.usb"
ACTIVITY = PACKAGE + "/com.polygen.studio.MainActivity"


def _adb(adb, *args, timeout=12):
    try:
        return subprocess.run([adb, *args], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        raise SystemExit(f"ADB timed out during {args[0]}. Reconnect the phone and try again.")


def _phone_status(adb):
    listing = _adb(adb, "devices", "-l")
    if listing.returncode:
        detail = listing.stderr.strip() or listing.stdout.strip()
        return None, "ADB could not list devices. " + detail[:250]
    phones = []
    for line in listing.stdout.splitlines():
        parts = line.split()
        if len(parts) < 2 or line.startswith(("List of devices", "*")):
            continue
        serial, state = parts[:2]
        if (serial.startswith("emulator-") or ":" in serial
                or "._adb-tls-" in serial or serial.startswith("????????")):
            continue
        phones.append((serial, state, any(p.startswith("usb:") for p in parts[2:])))
    if not phones:
        return None, ("No USB phone visible to ADB. Reconnect with a data cable, "
                      "select File transfer on the phone and keep it unlocked.")
    if len(phones) > 1:
        return None, "Multiple USB devices detected. Leave only your intended phone connected."
    serial, state, usb = phones[0]
    if state == "unauthorized":
        return None, "Phone detected. Unlock it and tap Allow on the USB debugging prompt for this PC."
    if state == "offline":
        return None, "Phone is offline. Unplug it, unlock it and reconnect it."
    if state != "device":
        return None, f"ADB reports {state}. Wait for Android to finish starting."
    # Some Windows platform-tools versions omit 'usb:' from devices -l.
    # Never select an ambiguous, wireless or virtual target as a fallback.
    if not usb:
        selected = _adb(adb, "-d", "get-serialno")
        usb = selected.returncode == 0 and selected.stdout.strip() == serial
        if not usb:
            path = _adb(adb, "-s", serial, "get-devpath")
            usb = path.returncode == 0 and path.stdout.strip().startswith("usb:")
        if not usb:
            config = _adb(adb, "-s", serial, "shell", "getprop", "sys.usb.state")
            usb = (config.returncode == 0 and "adb" in config.stdout.strip().split(",")
                   and serial.isalnum() and len(serial) >= 4)
        if not usb:
            return None, "ADB sees a device but cannot confirm USB. Reconnect the USB cable."
    return serial, "Ready"


def usb_device(adb, wait_seconds=90):
    deadline = time.monotonic() + wait_seconds
    last = None
    restarted = False
    started = time.monotonic()
    while True:
        serial, message = _phone_status(adb)
        if serial:
            break
        if last != message:
            print(message, flush=True)
            last = message
        if time.monotonic() >= deadline:
            raise SystemExit("Phone connection timed out. " + message)
        if (not restarted and message.startswith("No USB phone") and
                time.monotonic() - started >= 8):
            # Only restart an empty server, never interrupt another ADB device.
            current = _adb(adb, "devices")
            if current.returncode == 0 and current.stdout.strip() == "List of devices attached":
                print("Refreshing the empty ADB device list once...", flush=True)
                _adb(adb, "kill-server")
                _adb(adb, "start-server")
            restarted = True
        time.sleep(2)

    def device(*args, check=True, timeout=25):
        proc = _adb(adb, "-s", serial, *args, timeout=timeout)
        if proc.returncode and check:
            message = proc.stderr.strip() or proc.stdout.strip()
            if "INSTALL_FAILED_USER_RESTRICTED" in message:
                raise SystemExit("The phone declined the install. Check the installation prompt on the phone.")
            if "INSTALL_FAILED_UPDATE_INCOMPATIBLE" in message:
                raise SystemExit("Signing key mismatch. Keep the installed app and use its original build PC.")
            raise SystemExit(f"ADB {args[0]} failed. {message[:300]}")
        return proc.stdout.strip() if proc.returncode == 0 else ""

    if device("get-state", check=False) != "device":
        raise SystemExit("The phone disconnected. Reconnect the cable and try again.")
    if device("shell", "getprop", "ro.kernel.qemu", check=False) == "1":
        raise SystemExit("Connect a physical Android device.")
    return device, hashlib.sha256(serial.encode()).hexdigest()[:16]


def check_api(cert, port=PORT):
    context = ssl.create_default_context(cafile=str(cert))
    conn = http.client.HTTPSConnection("127.0.0.1", port, timeout=4, context=context)
    try:
        conn.request("GET", "/api/health", headers={"Origin": "https://localhost"})
        response = conn.getresponse()
        if response.status != 200 or json.loads(response.read(128)) != "ok":
            raise RuntimeError("USB API health check failed.")
        if response.getheader("Access-Control-Allow-Origin") != "https://localhost":
            raise RuntimeError("USB API rejected the Android WebView origin.")
    finally:
        conn.close()


def launch(device):
    output = device("shell", "am", "start", "-W", "-n", ACTIVITY)
    if "Status: ok" not in output or "Error:" in output:
        raise RuntimeError("USB app could not launch. Check the phone and rebuild the paired APK.")
    time.sleep(3)
    if not device("shell", "pidof", PACKAGE, check=False):
        raise RuntimeError("USB app exited during startup. Check Android WebView and app logs.")
    print("PolyGen USB is running. Verify 'USB connected' on the phone before signing in.")


async def serve(device, cert, key):
    import uvicorn
    server = uvicorn.Server(uvicorn.Config(
        "app.main:app", host="127.0.0.1", port=PORT, proxy_headers=False,
        ssl_keyfile=str(key), ssl_certfile=str(cert), access_log=False,
    ))
    task = asyncio.create_task(server.serve())
    port = f"tcp:{PORT}"
    mapped = False
    try:
        async with asyncio.timeout(60):
            while not server.started:
                if task.done():
                    await task
                    raise RuntimeError("USB API could not start. Check port 8843 and backend settings.")
                await asyncio.sleep(0.15)
        await asyncio.to_thread(check_api, cert)
        print("Local HTTPS health and Android origin checks passed.")
        device("reverse", "--no-rebind", port, port)
        mapped = True
        await asyncio.to_thread(launch, device)
        print("Leave this terminal open. Press Ctrl+C to stop.")
        await task
    finally:
        server.should_exit = True
        if mapped:
            device("reverse", "--remove", port, check=False)
        if not task.done():
            await task


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rebuild", action="store_true", help="Rebuild and install after code changes")
    parser.add_argument("--prepare", action="store_true", help="Prepare the debug certificate without a device")
    args = parser.parse_args()
    cert, key = identity(HOME, PUBLIC)
    if args.prepare:
        return
    adb = shutil.which("adb")
    print("Checking the USB cable and Android debugging. Waiting up to 90 seconds...", flush=True)
    if not adb:
        raise SystemExit("Add Android SDK platform-tools to PATH.")
    device, device_id = usb_device(adb)
    print("Authorized USB device detected.")
    phone_time = device("shell", "date", "+%s", check=False)
    if phone_time.isdigit() and abs(int(phone_time) - time.time()) > 5:
        print("Phone and computer clocks differ. Check automatic time on both before using TOTP.")
    os.chdir(ROOT / "backend")
    sys.path.insert(0, str(Path.cwd()))
    os.environ["POLYGEN_CORS_ORIGINS"] = "https://localhost"
    from app import owner
    with owner.auth._connection() as db:
        owner.schema(db)
        enrolled = db.execute("SELECT 1 FROM pg_owner").fetchone()
    if not enrolled:
        raise SystemExit("No owner found. Check the desktop database configuration before enrolling.")
    marker = HOME / f"installed-{device_id}.txt"
    fingerprint = hashlib.sha256(cert.read_bytes()).hexdigest()
    if (args.rebuild or not marker.exists() or marker.read_text() != fingerprint
            or not device("shell", "pm", "path", PACKAGE, check=False).startswith("package:")):
        from check_usb_build import check
        apk = build()
        check(apk, True)
        result = device("install", "-r", str(apk), timeout=180)
        if "Success" not in result or not device("shell", "pm", "path", PACKAGE).startswith("package:"):
            raise SystemExit("USB installation failed. Keep existing app data and check the signing key.")
        marker.write_text(fingerprint)
    try:
        asyncio.run(serve(device, cert, key))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
