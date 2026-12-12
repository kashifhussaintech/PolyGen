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
import javax.net.ssl.HttpsURLConnection;

/** Stream the authorized model into a document chosen by the owner. */
@CapacitorPlugin(name = "ModelExport")
public class ModelExport extends Plugin {
    private final AtomicBoolean pending = new AtomicBoolean();

    @PluginMethod
    public void save(PluginCall call) {
        String id = call.getString("asset", "");
        Uri base = Uri.parse(call.getString("endpoint", ""));
        if (!id.matches("[a-zA-Z0-9_-]{1,128}") || !"https".equals(base.getScheme())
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
        new Thread(() -> {
            HttpsURLConnection connection = null;
            try {
                URL url = new URL(call.getString("endpoint") + "/assets/" + call.getString("asset") + "/download");
                connection = (HttpsURLConnection) url.openConnection();
                connection.setInstanceFollowRedirects(false);
                connection.setConnectTimeout(15000);
                connection.setReadTimeout(60000);
                connection.setUseCaches(false);
                connection.setRequestProperty("Authorization", "Bearer " + call.getString("token"));
                if (connection.getResponseCode() != 200) throw new java.io.IOException();
                try (InputStream input = connection.getInputStream();
                     OutputStream output = getContext().getContentResolver().openOutputStream(target)) {
                    if (output == null) throw new java.io.IOException();
                    byte[] buffer = new byte[65536];
                    int size;
                    while ((size = input.read(buffer)) != -1) output.write(buffer, 0, size);
                }
                call.resolve();
            } catch (Exception e) {
                call.reject("Cannot save model");
            } finally {
                if (connection != null) connection.disconnect();
                pending.set(false);
            }
        }, "PolyGen-export").start();
    }
}
