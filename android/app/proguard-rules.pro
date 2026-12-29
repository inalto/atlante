# Mantiene le classi che il codice nativo (android-activity) cerca via JNI.
-keep class com.google.androidgamesdk.** { *; }
-keep class androidx.games.** { *; }
-keep class app.atlante.MainActivity { *; }
-keepclasseswithmembernames class * {
    native <methods>;
}
