#!/usr/bin/env bash
# Fails unless an app bundle is signed by the upload key.
#
# Usage: ANDROID_KEYSTORE_PASSWORD=... ANDROID_KEY_ALIAS=... \
#          scripts/ci/check_signer.sh <file.aab> <keystore>

set -euo pipefail

aab="${1:?Usage: $0 <file.aab> <keystore>}"
keystore="${2:?Usage: $0 <file.aab> <keystore>}"
[[ -f "$aab" ]] || { echo "::error::There is no app bundle at $aab."; exit 1; }

fingerprint() { awk '/SHA256:/ {print $2; exit}'; }
key="$(keytool -J-Duser.language=en -list -v -keystore "$keystore" -alias "${ANDROID_KEY_ALIAS:?}" \
  -storepass:env ANDROID_KEYSTORE_PASSWORD | fingerprint)"
# keytool fails on a bundle nobody signed: that is the answer, not an error.
signer="$(keytool -J-Duser.language=en -printcert -jarfile "$aab" | fingerprint || true)"
[[ -n "$key" ]] || { echo "::error::Could not read the upload key's certificate."; exit 1; }
if [[ "$signer" != "$key" ]]; then
  echo "::error::The app bundle is signed by ${signer:-nobody}, not by the upload key ($key). Does android/app's build file apply release-signing.gradle?"
  exit 1
fi
echo "Signed by the upload key ($key)"
