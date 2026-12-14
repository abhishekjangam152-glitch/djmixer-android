#!/usr/bin/env bash
# Builds DJMixer.apk: Android SDK + NDK, QuickJS for the phone (yt-dlp's JS engine), then Gradle.
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
SDK="${ANDROID_HOME:-$HOME/android-sdk}"
export ANDROID_HOME="$SDK" ANDROID_SDK_ROOT="$SDK"
NDK_VER="27.2.12479018"
QJS_TAG="${QJS_TAG:-v0.10.1}"

# 1. Android SDK (command-line tools, platform 35, build-tools, NDK)
if [ ! -x "$SDK/cmdline-tools/latest/bin/sdkmanager" ]; then
  mkdir -p "$SDK/cmdline-tools" && cd /tmp
  curl -fsSL -o clt.zip https://dl.google.com/android/repository/commandlinetools-linux-11076708_latest.zip
  unzip -q -o clt.zip -d "$SDK/cmdline-tools" && rm -rf "$SDK/cmdline-tools/latest"
  mv "$SDK/cmdline-tools/cmdline-tools" "$SDK/cmdline-tools/latest"
fi
yes | "$SDK/cmdline-tools/latest/bin/sdkmanager" --licenses >/dev/null || true
"$SDK/cmdline-tools/latest/bin/sdkmanager" "platform-tools" "platforms;android-35" "build-tools;35.0.0" "ndk;$NDK_VER" >/dev/null
echo "sdk.dir=$SDK" > "$HERE/local.properties"

# 2. QuickJS-ng for Android arm64 -> jniLibs/arm64-v8a/libqjs.so (an executable, extracted at install)
OUT="$HERE/app/src/main/jniLibs/arm64-v8a/libqjs.so"
if [ ! -s "$OUT" ]; then
  cd /tmp && rm -rf qjs-src && mkdir qjs-src
  curl -fsSL "https://github.com/quickjs-ng/quickjs/archive/refs/tags/$QJS_TAG.tar.gz" | tar xz -C qjs-src --strip-components=1
  cmake -S qjs-src -B qjs-build -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_TOOLCHAIN_FILE="$SDK/ndk/$NDK_VER/build/cmake/android.toolchain.cmake" \
    -DANDROID_ABI=arm64-v8a -DANDROID_PLATFORM=android-26 -DBUILD_SHARED_LIBS=OFF >/dev/null
  cmake --build qjs-build --target qjs_exe -j"$(nproc)" >/dev/null || cmake --build qjs-build --target qjs -j"$(nproc)"
  QBIN=$(find qjs-build -maxdepth 2 -type f -name qjs -perm -u+x | head -1)
  "$SDK/ndk/$NDK_VER/toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-strip" "$QBIN"
  mkdir -p "$(dirname "$OUT")" && cp "$QBIN" "$OUT"
fi

# 3. latest engine code
cp "$HERE"/../DJMixer/{engine,brain,app,dsp,aio,media}.py "$HERE/app/src/main/python/" 2>/dev/null || true

# 4. build
cd "$HERE"
gradle --no-daemon assembleRelease
ls -la app/build/outputs/apk/release/
