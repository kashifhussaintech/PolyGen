# Capacitor discovers plugins and callbacks reflectively from JS.
-keepattributes *Annotation*
-keep @com.getcapacitor.annotation.CapacitorPlugin class * extends com.getcapacitor.Plugin { *; }
-keepclassmembers class * {
    @android.webkit.JavascriptInterface <methods>;
}
