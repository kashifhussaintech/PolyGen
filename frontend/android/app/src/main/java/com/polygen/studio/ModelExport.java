package com.polygen.studio;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import androidx.activity.result.ActivityResult;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.ActivityCallback;
import com.getcapacitor.annotation.CapacitorPlugin;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.URL;
import java.util.concurrent.atomic.AtomicBoolean;
import java.net.HttpURLConnection;

/** Stream the authorized model into a document chosen by the owner. */
@CapacitorPlugin(name = "ModelExport")
public class ModelExport extends Plugin {
    private final AtomicBoolean pending = new AtomicBoolean();

    @PluginMethod
    public void save(PluginCall call) {
        String id = call.getString("asset", "");
        Uri base = Uri.parse(call.getString("endpoint", ""));
        boolean loopback = BuildConfig.DEBUG && "http".equals(base.getScheme())
            && ("127.0.0.1".equals(base.getHost()) || "localhost".equals(base.getHost()));
        if (!id.matches("[a-zA-Z0-9_-]{1,128}") || (!loopback && !"https".equals(base.getScheme()))
                || base.getHost() == null || base.getUserInfo() != null
                || !"/api".equals(base.getPath()) || base.getQuery() != null
                || base.getFragment() != null || call.getString("token", "").length() != 64) {
            call.reject("Invalid model request");
            return;
        }
        if (!pending.compareAndSet(false, true)) {
            call.reject("Export already active");
            return;
        }
        if (call.getBoolean("share", false)) {
            transfer(call, null);
            return;
        }
        Intent pick = new Intent(Intent.ACTION_CREATE_DOCUMENT)
            .addCategory(Intent.CATEGORY_OPENABLE)
            .setType("model/gltf-binary")
            .putExtra(Intent.EXTRA_TITLE, "PolyGen-" + id + ".glb");
        try {
            startActivityForResult(call, pick, "destination");
        } catch (RuntimeException ex) {
            pending.set(false);
            call.reject("Cannot open document picker");
        }
    }

    @ActivityCallback
    private void destination(PluginCall call, ActivityResult result) {
        if (call == null) { pending.set(false); return; }
        Intent data = result.getData();
        Uri target = data == null ? null : data.getData();
        if (result.getResultCode() != Activity.RESULT_OK || target == null || !"content".equals(target.getScheme())) {
            pending.set(false);
            call.reject("Cancelled");
            return;
        }
        transfer(call, target);
    }

    private void transfer(PluginCall call, Uri target) {
        new Thread(() -> {
            HttpURLConnection connection = null;
            try {
                URL url = new URL(call.getString("endpoint") + "/assets/" + call.getString("asset") + "/download");
                connection = (HttpURLConnection) url.openConnection();
                connection.setInstanceFollowRedirects(false);
                connection.setConnectTimeout(15000);
                connection.setReadTimeout(60000);
                connection.setUseCaches(false);
                connection.setRequestProperty("Authorization", "Bearer " + call.getString("token"));
                if (connection.getResponseCode() != 200) throw new java.io.IOException();
                java.io.File share = null;
                if (target == null) {
                    java.io.File dir = new java.io.File(getContext().getCacheDir(), "exports");
                    if (!dir.isDirectory() && !dir.mkdirs()) throw new java.io.IOException();
                    share = java.io.File.createTempFile("PolyGen-", ".glb", dir);
                }
                try (InputStream input = connection.getInputStream();
                     OutputStream output = share != null ? new java.io.FileOutputStream(share) : getContext().getContentResolver().openOutputStream(target)) {
                    if (output == null) throw new java.io.IOException();
                    byte[] buffer = new byte[65536];
                    int size;
                    while ((size = input.read(buffer)) != -1) output.write(buffer, 0, size);
                }
                if (share == null) {
                    call.resolve();
                } else {
                    Uri uri = androidx.core.content.FileProvider.getUriForFile(getContext(),
                        getContext().getPackageName() + ".fileprovider", share);
                    Intent send = new Intent(Intent.ACTION_SEND).setType("model/gltf-binary")
                        .putExtra(Intent.EXTRA_STREAM, uri).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                    getActivity().runOnUiThread(() -> {
                        try {
                            getActivity().startActivity(Intent.createChooser(send, "Share model"));
                            call.resolve();
                        } catch (RuntimeException failure) { call.reject("Cannot share model"); }
                    });
                }
            } catch (Exception e) {
                call.reject("Cannot save model");
            } finally {
                if (connection != null) connection.disconnect();
                pending.set(false);
            }
        }, "PolyGen-export").start();
    }
}
