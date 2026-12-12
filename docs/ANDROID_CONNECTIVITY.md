# PolyGen for Android

The debug app packages the Studio interface for Android 8.0 and later. It uses the Studio API for sign-in, jobs, assets and Foundry. Generation and training still run on the configured server and workers. The phone renders the preview.

## Connect to your Studio

1. Follow [owner enrollment](OWNER.md) on the computer running the Studio API. Keep the API on loopback behind a trusted HTTPS proxy reachable over your private network. Forward the /api path unchanged. Allow the Android WebView origin `https://localhost` in `POLYGEN_CORS_ORIGINS` alongside any required Studio web origin.
2. From the phone on that network, open your Studio domain with `/api/health` appended. Verify a valid certificate and a healthy response from `polygen-api`. A website-only deployment cannot serve Studio requests.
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
