"""Run with python -m unittest discover -s scripts -p test_android_usb.py."""
import asyncio
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
import ssl
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import Mock, patch

import android_usb as usb


class BuildTests(unittest.TestCase):
    def test_incomplete_dependencies_are_never_cleaned_in_place(self):
        with TemporaryDirectory() as temp:
            front = Path(temp) / "frontend"
            android = front / "android"
            for name in ("src", "public", "node_modules", "android/app/src/usb/res/raw"):
                (front / name).mkdir(parents=True)
            locked = front / "node_modules/esbuild.exe"
            locked.write_bytes(b"running")
            cert = Path("android/app/src/usb/res/raw/usb_host.pem")
            (front / cert).write_bytes(b"public cert")
            (front / "package-lock.json").write_text("{}")
            (front / ".env").write_text("local")
            calls = []

            def run(cmd, *, cwd, check, env=None):
                self.assertTrue(check)
                self.assertFalse(cwd.is_relative_to(front))
                calls.append((cmd, cwd))
                if cmd[1] == "ci":
                    self.assertFalse((cwd / "node_modules").exists())
                    self.assertFalse((cwd / ".env").exists())
                    self.assertTrue((cwd / "package-lock.json").is_file())
                    self.assertEqual((cwd / cert).read_bytes(), b"public cert")
                elif cmd[1] == "run":
                    self.assertEqual(env["VITE_POLYGEN_USB"], "1")
                    self.assertEqual(cwd, calls[0][1])
                else:
                    self.assertIn("-PpolygenUsb", cmd)
                    output = cwd / "app/build/outputs/apk/debug/app-debug.apk"
                    output.parent.mkdir(parents=True)
                    output.write_bytes(b"fixture")

            with patch.object(usb, "FRONT", front), patch.object(usb, "ANDROID", android), \
                    patch.object(usb.shutil, "which", return_value="npm"), \
                    patch.object(usb.subprocess, "run", side_effect=run):
                result = usb.build()
            self.assertEqual(len(calls), 3)
            self.assertFalse(calls[0][1].exists())
            self.assertEqual(result.read_bytes(), b"fixture")
            self.assertEqual(locked.read_bytes(), b"running")


class PhoneTests(unittest.TestCase):
    def test_detects_phone_states(self):
        for line, reason in [
                ("", "No USB phone"), ("xyz unauthorized", "tap Allow"),
                ("xyz offline", "offline"), ("one device\ntwo device", "Multiple"),
                ("emulator-5554 device", "No USB phone"),
                ("192.168.1.1:5555 device", "No USB phone"),
                ("adb-name._adb-tls-connect._tcp device", "No USB phone")]:
            with self.subTest(line=line), patch.object(usb, "_adb", return_value=
                    subprocess.CompletedProcess([], 0, "List of devices attached\n" + line, "")):
                with self.assertRaisesRegex(SystemExit, reason):
                    usb.usb_device("adb", wait_seconds=0)

    def test_windows_list_fallback(self):
        def run(adb, *args, **kw):
            values = {("devices", "-l"): "testdevice device model:Phone",
                      ("-s", "testdevice", "shell", "getprop", "sys.usb.state"): "mtp,adb"}
            return subprocess.CompletedProcess(args, int(args not in values), values.get(args, ''), '')
        with patch.object(usb, '_adb', side_effect=run):
            self.assertEqual(usb._phone_status('adb'), ('testdevice', 'Ready'))

    def test_waits_for_approval_and_pins_target(self):
        states = iter(['unauthorized', 'device'])
        def run(args, **kw):
            if args[1:] == ['devices', '-l']:
                return subprocess.CompletedProcess(args, 0, f'testdevice {next(states)} usb:2', '')
            self.assertEqual(args[1:3], ['-s', 'testdevice'])
            return subprocess.CompletedProcess(args, 0, 'device' if args[-1] == 'get-state' else '', '')
        with patch.object(usb.subprocess, 'run', side_effect=run), patch.object(usb.time, 'sleep'):
            device, device_id = usb.usb_device('adb')
            device('reverse', '--list')
            self.assertNotIn('testdevice', device_id)

    def test_single_usb_with_emulator(self):
        rows = "List of devices attached\nemulator-5554 device\nphone device usb:1"
        with patch.object(usb, '_adb', return_value=subprocess.CompletedProcess([], 0, rows, '')):
            self.assertEqual(usb._phone_status('adb'), ('phone', 'Ready'))

    def test_launch_requires_process(self):
        with patch.object(usb.time, 'sleep'):
            with self.assertRaises(RuntimeError):
                usb.launch(Mock(side_effect=['Status: ok', '']))
            with self.assertRaises(RuntimeError):
                usb.launch(Mock(return_value='Error: Activity not found'))
            device = Mock(side_effect=['Status: ok', '123'])
            usb.launch(device)
            device.assert_any_call('shell', 'pidof', 'com.polygen.studio.usb', check=False)

    def test_loopback_tls_and_webview_origin(self):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self.send_response(200 if self.path == '/api/health' else 404)
                if self.server.allow:
                    self.send_header('Access-Control-Allow-Origin', self.headers['Origin'])
                self.end_headers()
                self.wfile.write(b'"ok"')

            def do_OPTIONS(self):
                valid = (self.path == "/api/auth/login"
                         and self.headers.get("Origin") == "https://localhost"
                         and self.headers.get("Access-Control-Request-Method") == "POST"
                         and self.headers.get("Access-Control-Request-Headers") == "content-type")
                self.send_response(200 if valid else 400)
                self.send_header("Access-Control-Allow-Origin", "https://localhost")
                self.send_header("Access-Control-Allow-Methods", "GET, POST")
                if self.server.allow_json:
                    self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
                self.end_headers()

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cert, key = usb.identity(root, root / 'public.pem')
            self.assertNotIn(b'PRIVATE KEY', (root / 'public.pem').read_bytes())
            self.assertEqual(cert.read_bytes(), (root / 'public.pem').read_bytes())
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(cert, key)
            with HTTPServer(('127.0.0.1', 0), Handler) as server:
                server.socket = context.wrap_socket(server.socket, server_side=True)
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    server.allow = True
                    server.allow_json = True
                    usb.check_api(cert, server.server_port)
                    server.allow_json = False
                    with self.assertRaisesRegex(RuntimeError, 'sign-in preflight'):
                        usb.check_api(cert, server.server_port)
                    server.allow = False
                    with self.assertRaisesRegex(RuntimeError, 'origin'):
                        usb.check_api(cert, server.server_port)
                finally:
                    server.shutdown()
                    thread.join()

    def test_repairs_usb_tunnel_only_when_missing(self):
        port = "tcp:8843"
        device = Mock(side_effect=[SystemExit("disconnected"), "UsbFfs tcp:8080 tcp:8080", "",
                                   "UsbFfs tcp:8843 tcp:8843", "UsbFfs tcp:8843 tcp:9999"])
        self.assertEqual(usb.ensure_reverse(device, port), "offline")
        self.assertEqual(usb.ensure_reverse(device, port), "restored")
        self.assertEqual(usb.ensure_reverse(device, port), "ready")
        self.assertEqual(usb.ensure_reverse(device, port), "conflict")
        writes = [call.args for call in device.call_args_list if call.args[1] != "--list"]
        self.assertEqual(writes, [("reverse", "--no-rebind", port, port)])

    def test_reconnect_race_does_not_replace_existing_tunnel(self):
        device = Mock(side_effect=["", SystemExit("already mapped")])
        self.assertEqual(usb.ensure_reverse(device, "tcp:8843"), "offline")
        self.assertEqual(device.call_count, 2)

    def test_reverse_cleanup_on_failure(self):
        class Server:
            started = True
            should_exit = False
            async def serve(self):
                while not self.should_exit:
                    await asyncio.sleep(0.01)
        with patch('uvicorn.Server', return_value=Server()), patch.object(usb, 'check_api'), \
                patch.object(usb, 'launch', side_effect=RuntimeError('launch failed')):
            device = Mock()
            with self.assertRaisesRegex(RuntimeError, 'launch failed'):
                asyncio.run(usb.serve(device, 'cert', 'key'))
            device.assert_called_with('reverse', '--remove', 'tcp:8843', check=False)
            device = Mock(side_effect=RuntimeError('busy'))
            with self.assertRaisesRegex(RuntimeError, 'busy'):
                asyncio.run(usb.serve(device, 'cert', 'key'))
            device.assert_called_once_with('reverse', '--no-rebind', 'tcp:8843', 'tcp:8843')


if __name__ == '__main__':
    unittest.main()
