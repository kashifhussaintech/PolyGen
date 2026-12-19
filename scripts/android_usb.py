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
from tempfile import TemporaryDirectory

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


def _assemble(front, npm):
    env = dict(os.environ, VITE_POLYGEN_USB="1")
    subprocess.run([npm, "run", "cap:sync"], env=env, cwd=front, check=True)
    android = front / "android"
    wrapper = [str(android / "gradlew.bat")] if os.name == "nt" else ["bash", "gradlew"]
    subprocess.run([*wrapper, "--no-daemon", "-PpolygenUsb", "-Pandroid.builder.sdkDownload=false",
                    ":app:assembleDebug"], cwd=android, check=True)
    return android / "app/build/outputs/apk/debug/app-debug.apk"


def build(*, isolated=False):
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        raise SystemExit("Install Node.js 24 with npm.")
    suffix = ".cmd" if os.name == "nt" else ""
    if not isolated and all((FRONT / "node_modules/.bin" / (tool + suffix)).is_file()
                            for tool in ("cap", "vite", "tsc")):
        return _assemble(FRONT, npm)

    # npm ci removes node_modules first, which fails on a running Windows esbuild.
    # Stage only build inputs, including this PC's public USB certificate.
    print("Building in a temporary folder. Existing frontend dependencies will stay untouched.", flush=True)
    with TemporaryDirectory(prefix="pg-usb-", ignore_cleanup_errors=True) as temp:
        staged = Path(temp) / "frontend"
        staged.mkdir()
        for pattern in ("package*.json", "tsconfig*.json", "index.html", "vite.config.*",
                        "capacitor.config.*", "postcss.config.*", "tailwind.config.*"):
            for source in FRONT.glob(pattern):
                shutil.copy2(source, staged / source.name)
        ignore = shutil.ignore_patterns("node_modules", "build", ".gradle", ".idea", ".env*",
                                        "*.key", "*.keystore", "*.jks", "capacitor-cordova-android-plugins")
        for name in ("src", "public", "android"):
            shutil.copytree(FRONT / name, staged / name, ignore=ignore)
        subprocess.run([npm, "ci", "--include=dev", "--no-audit", "--no-fund"], cwd=staged, check=True)
        apk = _assemble(staged, npm)
        output = ANDROID / "app/build/outputs/apk/usb/PolyGen-USB-debug.apk"
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(apk, output)
    print(f"USB APK built at {output}", flush=True)
    return output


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
        # A simple GET can pass even when WebView blocks a JSON POST.
        conn.request("OPTIONS", "/api/auth/login", headers={
            "Origin": "https://localhost",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        })
        response = conn.getresponse()
        response.read()
        methods = response.getheader("Access-Control-Allow-Methods", "").split(",")
        headers = response.getheader("Access-Control-Allow-Headers", "").split(",")
        if (response.status not in (200, 204)
                or response.getheader("Access-Control-Allow-Origin") != "https://localhost"
                or "POST" not in {m.strip().upper() for m in methods}
                or "content-type" not in {h.strip().lower() for h in headers}):
            raise RuntimeError("USB API rejected the Android sign-in preflight. Check CORS settings.")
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


def ensure_reverse(device, port):
    """Only repair a missing tunnel on the original, serial-pinned device."""
    try:
        listing = device("reverse", "--list", timeout=5)
        for line in listing.splitlines():
            fields = line.split()
            if len(fields) >= 2 and fields[-2] == port:
                return "ready" if fields[-1] == port else "conflict"
        device("reverse", "--no-rebind", port, port, timeout=5)
        return "restored"
    except (SystemExit, OSError):
        # The ADB wrapper reports missing devices and timeouts via SystemExit.
        return "offline"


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
        print("Local HTTPS, Android origin and sign-in preflight checks passed.")
        device("reverse", "--no-rebind", port, port)
        mapped = True
        await asyncio.to_thread(launch, device)
        print("Leave this terminal open. Press Ctrl+C to stop.")
        previous = "ready"
        while not task.done():
            done, _ = await asyncio.wait({task}, timeout=5)
            if done or server.should_exit:
                break
            state = await asyncio.to_thread(ensure_reverse, device, port)
            if state == "conflict":
                mapped = False
            elif state == "restored":
                mapped = True
            if state == "offline" and previous != state:
                print("USB disconnected. Reconnect the same phone to resume.", flush=True)
            elif state == "conflict" and previous != state:
                print("USB port 8843 is in use by another mapping. Leaving it unchanged.", flush=True)
            elif state == "restored" or (state == "ready" and previous == "offline"):
                print("USB reconnected. Return to PolyGen and use a fresh sign-in code.", flush=True)
            previous = state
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
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--prepare", action="store_true", help="Prepare the debug certificate without a device")
    mode.add_argument("--build-only", action="store_true", help="Build a paired APK in isolation without ADB")
    args = parser.parse_args()
    cert, key = identity(HOME, PUBLIC)
    if args.prepare:
        return
    if args.build_only:
        from check_usb_build import check
        check(build(isolated=True), True)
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
        apk = build(isolated=args.rebuild)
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
