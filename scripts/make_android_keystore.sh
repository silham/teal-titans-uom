#!/usr/bin/env bash
# Makes the key that signs the Android release APKs, and the two values to store as GitHub secrets.
# Run it once. Android installs an update only if it is signed with the same key as the installed app,
# so keep a copy of the output folder somewhere safe: a lost key cannot be recreated.
#
#   scripts/make_android_keystore.sh [output-folder]      (default: ~/pharmalens-signing)
set -euo pipefail

out="${1:-$HOME/pharmalens-signing}"
repo="$(cd "$(dirname "$0")/.." && pwd -P)"

if [ -e "$out/release.jks" ]; then
  echo "A key already exists at $out/release.jks. Nothing was changed." >&2
  exit 1
fi

umask 077
mkdir -p "$out"
out="$(cd "$out" && pwd -P)"
case "$out/" in
  "$repo"/*)
    rmdir "$out" 2>/dev/null || true
    echo "Choose a folder outside the repository: the key must never be committed." >&2
    exit 1 ;;
esac

KEYSTORE_PASSWORD="$(openssl rand -hex 24)"
export KEYSTORE_PASSWORD

keytool -genkeypair -keystore "$out/release.jks" -storetype PKCS12 \
  -storepass:env KEYSTORE_PASSWORD -keypass:env KEYSTORE_PASSWORD \
  -alias pharmalens -keyalg RSA -keysize 4096 -validity 10000 -dname "CN=PharmaLens"

printf '%s' "$KEYSTORE_PASSWORD" > "$out/ANDROID_KEYSTORE_PASSWORD.txt"
base64 < "$out/release.jks" | tr -d '\n' > "$out/ANDROID_KEYSTORE_BASE64.txt"

cat <<MESSAGE

Key written to $out

In the GitHub repository, open Settings > Secrets and variables > Actions and add two repository
secrets. Each takes the whole content of the file with the same name:

  ANDROID_KEYSTORE_BASE64      $out/ANDROID_KEYSTORE_BASE64.txt
  ANDROID_KEYSTORE_PASSWORD    $out/ANDROID_KEYSTORE_PASSWORD.txt

On a Mac, "pbcopy < FILE" copies a file's content to the clipboard.
Then back up the folder, for example in a password manager.
MESSAGE
