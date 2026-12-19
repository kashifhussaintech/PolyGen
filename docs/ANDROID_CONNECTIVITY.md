# PolyGen for Android

The debug app packages the Studio interface for Android 8.0 and later. It uses the Studio API for sign-in, jobs, assets and Foundry. Generation and training still run on the configured server and workers. The phone renders the preview.

## Windows USB development

Use this mode to run the API on your PC without opening a LAN port. The regular GitHub APK cannot authenticate your PC's development certificate. Build the separate **PolyGen USB** app once on that PC. No system certificate installation is required.

1. Open the updated repository in VS Code. Preserve any local Android, package, environment and database changes. Use a separate worktree if those files would conflict. A new worktree uses a separate database unless configured to point at your existing data. Check the database location before enrolling. Use the same backend environment settings and generation provider as desktop Studio.
2. Install Python 3.11, Node 24, JDK 21, Android Platform 37.0, Build Tools 37 and platform tools. Connect one phone by USB and authorize USB debugging for your PC.
3. In PowerShell at the repository root run the following command. It prepares the Python environment, checks for an existing owner, builds and checks the paired APK, then installs it. The launcher checks local HTTPS, the WebView origin and the JSON sign-in preflight before opening the USB connection. If the owner is missing, check the desktop database path first.

```powershell
.\scripts\android-usb.ps1 -Rebuild
```

   `-Rebuild` creates a temporary frontend with its own dependencies. This lets the USB build run when Windows has locked the project's `esbuild.exe`. The paired APK is saved at `frontend/android/app/build/outputs/apk/usb/PolyGen-USB-debug.apk`. To build and check it without installing or starting the server, run `.\backend\.venv\Scripts\python.exe .\scripts\android_usb.py --build-only` after setting up the dependencies and Android SDK.

4. The launcher opens **PolyGen USB** and checks that the process stays running. Leave the terminal open. Wait for **USB connected** on the phone. If needed, tap **Check again**. Then sign in with your password and a fresh authenticator code. The app uses `https://127.0.0.1:8843/api` through USB automatically. Try a small generation, open the result and save the GLB with the document picker. Provider configuration and GPU availability still determine generation time.
5. Sign out before disconnecting. Press Ctrl+C to stop the API and remove the reverse mapping. On future connections run `.\scripts\android-usb.ps1` without the rebuild flag. Rebuild after updates, changing PCs or replacing your certificate. If the terminal was terminated unexpectedly, verify `adb -d reverse --list` before removing an abandoned PolyGen mapping with `adb -d reverse --remove tcp:8843`.

If USB drops, reconnect the same phone and leave the launcher open. It checks the port every five seconds and restores a missing mapping without replacing a conflicting one. The sign-in screen refreshes after you return from the authenticator. If a login response was interrupted, wait for a fresh code and submit once. The app never resends your credentials automatically. An HTTP 401 means the server received and rejected the attempt. If the terminal is closed, restart the launcher without `-Rebuild`.

The USB app has its own ID, `com.polygen.studio.usb`, so your original app stays installed. Protect the private key under `%LOCALAPPDATA%\PolyGen\usb`. Only the public certificate is packaged and trusted for the loopback address. The script restricts the API origin to the Android WebView and binds the server only to PC loopback. Use a trusted PC and disable USB debugging when you finish.

## Connect the standard app to a private HTTPS server

1. Follow [owner enrollment](OWNER.md) on the computer running the Studio API. Keep the API on loopback behind a trusted HTTPS proxy reachable over your private network. Forward the /api path unchanged. Allow the Android WebView origin `https://localhost` in `POLYGEN_CORS_ORIGINS` alongside any required Studio web origin.
2. From the phone on that network, open your Studio domain with `/api/health` appended. Verify a valid certificate and the JSON string `"ok"`. When the app sees this response, it also checks that `/api/auth/me` rejects a request without credentials. A single HTTP 401 for that check is expected. The app also accepts a health response that identifies `polygen-api` as `healthy`.
3. Open PolyGen and enter that same HTTPS domain. Tap **Check connection**. Verify the domain on the owner screen before entering your password and a fresh authenticator code. HTTP and mixed content are disabled. Android saves the server address separately from the temporary sign-in session.
4. Open **Create**, rotate a model, try **Wireframe** and reset the view. Under **Library** choose **Download GLB** and select a private destination in the Android document picker. Check that the file opens. Open **Foundry** to confirm your projects are present.
5. Tap **Sign out** while connected. Use **Change server** on the sign-in screen to forget the endpoint. No rebuild is needed to change servers. A login on another device replaces your previous Studio session.

## Build or update on Windows

Use a fresh checkout if your older Android project contains local changes. With Node 24, JDK 21, Android SDK 37 and platform tools installed, run from the repository root.

```powershell
Set-Location .\frontend
npm ci
npm test
npm run android:debug
adb install -r .\android\app\build\outputs\apk\debug\app-debug.apk
```

An update to com.polygen.studio requires the same signing key. If a previous debug build came from your PC, build from that same Windows account with its original debug keystore. GitHub Actions uses a temporary debug key and its APK may fail to install over an existing copy. Keep the existing app and local data intact if a signature mismatch occurs.

The Android debug build workflow runs frontend tests, builds and syncs web assets, assembles a debug APK and verifies its signature. Its downloadable artifact is for testing. Device checks and release signing are separate steps.
