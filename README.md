# DJMixer for Android

DJMixer running fully on the phone: YouTube search and download, beat and key analysis,
the DJ Brain, Quick Mix and Studio. Mixes are saved as `.m4a` in **Music/DJMixer**.

- `app/src/main/python/`: the mixing engine (Python, runs inside the app with Chaquopy)
- `app/src/main/java/.../AudioBridge.kt`: Android's own audio decoder and AAC encoder (no FFmpeg)
- `.github/workflows/build-apk.yml`: GitHub builds the APK on every push and publishes it under **Releases**
