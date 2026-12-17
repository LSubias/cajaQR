#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
: "${ANDROID_HOME:?Configurá ANDROID_HOME con la ruta al SDK de Android}"
: "${JAVA_HOME:?Configurá JAVA_HOME con la ruta al JDK}"
export PATH="$JAVA_HOME/bin:$PATH"
build_tools="$ANDROID_HOME/build-tools/34.0.0"
platform="$ANDROID_HOME/platforms/android-34/android.jar"
output="${1:-$PWD/build/CajaQR-prueba.apk}"
work_dir="$(mktemp -d)"
trap 'rm -rf -- "$work_dir"' EXIT

key_dir="${XDG_DATA_HOME:-$HOME/.local/share}/cajaqr-android"
install -d -m 700 "$key_dir"
key_store="$key_dir/prueba.jks"
if [[ ! -f "$key_store" ]]; then
    (umask 077
     "$JAVA_HOME/bin/keytool" -genkeypair -keystore "$key_store" \
        -storepass android -alias cajaqr-prueba -keypass android \
        -dname "CN=Caja QR Prueba" -keyalg RSA -keysize 2048 -validity 3650)
fi

mkdir -p "$work_dir/classes" "$work_dir/dex" "$(dirname -- "$output")"
"$JAVA_HOME/bin/javac" -parameters --release 8 -classpath "$platform" -d "$work_dir/classes" \
    src/com/neda/cajaqr/MainActivity.java
"$JAVA_HOME/bin/jar" cf "$work_dir/classes.jar" -C "$work_dir/classes" .
"$build_tools/d8" --min-api 24 --lib "$platform" --output "$work_dir/dex" "$work_dir/classes.jar"
"$build_tools/aapt2" compile --dir res -o "$work_dir/resources.zip"
"$build_tools/aapt2" link -I "$platform" --manifest AndroidManifest.xml \
    -o "$work_dir/resources.apk" "$work_dir/resources.zip"
cp "$work_dir/resources.apk" "$work_dir/unsigned.apk"
(cd "$work_dir/dex" && zip -q ../unsigned.apk classes.dex)
"$build_tools/zipalign" -f 4 "$work_dir/unsigned.apk" "$work_dir/aligned.apk"
"$build_tools/apksigner" sign --ks "$key_store" --ks-key-alias cajaqr-prueba \
    --ks-pass pass:android --key-pass pass:android --out "$output" "$work_dir/aligned.apk"
"$build_tools/apksigner" verify --verbose "$output"
