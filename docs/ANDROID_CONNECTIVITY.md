# Android API connectivity

The Android APK contains the frontend bundle. Vite embeds `VITE_API_BASE_URL` at build time; the APK cannot use the Vite development proxy.

## Configure the repository-level environment

Create or edit `.env` in the repository root (next to `.env.example`). Keep backend secrets in this file and do not commit it.

For the Android phone on the same Wi-Fi as the development PC:

```dotenv
VITE_API_BASE_URL=http://YOUR_PC_LAN_IP:8000/api
POLYGEN_CORS_ORIGINS=http://127.0.0.1:5173,http://localhost:5173,https://localhost
```

Replace `YOUR_PC_LAN_IP` with the PC's Wi-Fi IPv4 address from `ipconfig`, for example `192.168.1.5`. Do not use `127.0.0.1` for a phone on Wi-Fi; that address points to the phone itself.

The backend must listen on all interfaces:

```powershell
Set-Location .\backend
& ".\.venv311\Scripts\python.exe" -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Allow inbound TCP port 8000 on the Windows Private network profile. Keep the PC and phone on the same trusted Wi-Fi. Do not expose this development API directly to the public internet.

## Rebuild the APK after changing the URL

Vite embeds the URL during the build, so changing `.env` alone does not update an already-installed APK:

```powershell
Set-Location .\frontend
npm run android:debug
adb install -r .\android\app\build\outputs\apk\debug\app-debug.apk
```

Before installing, open `http://YOUR_PC_LAN_IP:8000/api/health` on the phone browser. It should return a healthy API response. If that URL does not load, check the backend process, Windows firewall and Wi-Fi isolation before debugging the APK.

The Capacitor Android WebView origin is `https://localhost` by default; include it in `POLYGEN_CORS_ORIGINS`. The Vite configuration loads the repository-level `.env` so the same `VITE_API_BASE_URL` is applied to the Android production build.
