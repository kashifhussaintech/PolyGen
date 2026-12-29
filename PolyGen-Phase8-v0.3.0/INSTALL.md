# PolyGen 0.3.0 (3) installation

## On the Samsung M14

The standard debug package is com.polygen.studio. The separate USB edition com.polygen.studio.usb is unchanged. Use only on a development phone with a trusted computer. Debug builds support WebView inspection.

1. Verify the APK SHA-256 against SHA256SUMS.txt with PowerShell Get-FileHash. Check adb devices -l for the authorized SM-M146B.
2. To repeat the update, open PowerShell in this folder and run the following command. If Android reports a different signer, stop and obtain the matching signed build. Never uninstall or clear data to work around a mismatch.

    adb -s RZCW71381WW install -r .\PolyGen-debug.apk

3. For an existing private server, select its HTTPS origin and use the enrolled owner and a fresh authenticator code. No credentials ship in this folder.

## Local USB development

Extract PolyGen-Phase8-Source.zip to a new directory. Follow README.md to install dependencies and enroll a new local owner only if this isolated copy needs one. Do not replace an existing owner. Set the backend's allowed origins to include https://localhost. The supplied template already includes it.

In one PowerShell window at the extracted root run

    backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8017

In a second window run

    adb -s RZCW71381WW reverse --no-rebind tcp:8017 tcp:8017

If a mapping exists, verify it with adb reverse --list first. Choose Change server in the app if necessary and connect USB Local Studio. This button uses http://127.0.0.1:8017 only in the opted-in debug build. Keep the cable attached. Stop the server with Ctrl+C and remove your development mapping when finished.

    adb -s RZCW71381WW reverse --remove tcp:8017

For a local rebuild, install the Android SDK and a compatible Java runtime and follow README.md. Enable the loopback option only in the debug build shell.

    $env:VITE_POLYGEN_ALLOW_LOCALHOST='1'
    $env:VITE_API_BASE_URL='/api'
    npm.cmd --prefix frontend run android:debug

Build production frontend assets in a clean shell without debug flags. Keep demo authentication off. Provider credentials belong only on the server. The hosted GPU Space still needs its own approved update.
