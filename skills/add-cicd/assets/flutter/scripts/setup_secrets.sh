#!/usr/bin/env bash
# Puts the keys the workflows need in this repository's GitHub secrets. Run it
# yourself, in a terminal: it asks for passwords, which never appear on screen,
# in a file of this repository or in the process list. It can run again at any
# time, and an empty answer leaves a secret as it is.
#
#   ./scripts/setup_secrets.sh             every part .github/cicd.json needs, asking first
#   ./scripts/setup_secrets.sh <part>...   only these parts:
#
#   ios       the App Store Connect API key and the Apple Distribution certificate
#   android   the upload key: makes it, or takes one that exists
#   play      Google Play's service account
#   files     the files in secret_files, which git does not hold
#   packages  a token that reads the private repositories pubspec.yaml names
#   mail      the mail server and who hears of a run
#
# It needs gh, signed in to an account that administers the repository. With
# another account's token: GH_TOKEN="$(gh auth token --user <name>)" before it.

set -euo pipefail
cd "$(dirname "$0")/.."

PARTS="ios android play files packages mail"
chosen="$*"
for part in $chosen; do
  case " $PARTS " in
    *" $part "*) ;;
    *) echo "Unknown part '$part'. The parts: $PARTS" >&2; exit 1 ;;
  esac
done

stop() { echo "$1" >&2; exit 1; }
ask() {
  local answer
  read -r -p "$1 [y/N] " answer
  [[ "$answer" =~ ^[Yy]$ ]]
}
# file_at <question>: a file's path in $file, or nothing when it is left empty.
file_at() {
  read -r -p "$1 " file
  file="${file/#\~/$HOME}"
  file="${file%\'}"; file="${file#\'}" # a path dropped on the terminal may be quoted
  if [[ -n "$file" && ! -f "$file" ]]; then stop "There is no file at $file."; fi
}
# secret <name>: sets it to standard input.
secret() {
  gh secret set "$1" --repo "$repo" > /dev/null || stop "Could not set $1 on $repo."
  echo "  set $1"
}
encoded() { base64 < "$1" | tr -d '\n'; }
from_config() {
  python3 -c '
import json, sys
config = json.load(open(".github/cicd.json"))
flavors = config["flavors"].values()
print({
    "name": config["app_name"],
    "ios": "true" if any(f.get("ios") for f in flavors) else "",
    "android": "true" if any(f.get("android") for f in flavors) else "",
    "files": "true" if config.get("secret_files") else "",
    "id": next((f["android"]["application_id"] for f in flavors if f.get("android")), ""),
}[sys.argv[1]])' "$1"
}
# wanted <part> <yes when the project needs it> <question>
wanted() {
  if [[ -n "$chosen" ]]; then
    case " $chosen " in *" $1 "*) return 0 ;; *) return 1 ;; esac
  fi
  [[ -n "$2" ]] && ask "$3"
}

command -v gh > /dev/null || stop "gh is missing: https://cli.github.com"
python3 scripts/ci/config.py check
repo="$(gh repo view --json nameWithOwner --jq .nameWithOwner)" \
  || stop "gh cannot see this repository. Is it on GitHub, and is gh signed in to an account that can open it?"
echo "The secrets go to $repo."
ask "Is that right?" || stop "Nothing was set."

if wanted ios "$(from_config ios)" "Set Apple's keys?"; then
  echo "App Store Connect → Users and Access → Integrations: a team key with the App Manager role."
  read -r -p "Key ID: " value
  if [[ -n "$value" ]]; then printf '%s' "$value" | secret ASC_KEY_ID; fi
  read -r -p "Issuer ID: " value
  if [[ -n "$value" ]]; then printf '%s' "$value" | secret ASC_ISSUER_ID; fi
  file_at "The key's file (AuthKey_….p8):"
  if [[ -n "$file" ]]; then
    grep -q "PRIVATE KEY" "$file" || stop "$file is not a .p8 key."
    encoded "$file" | secret ASC_KEY_P8_BASE64
  fi
  file_at "The Apple Distribution certificate with its private key (.p12):"
  if [[ -n "$file" ]]; then
    read -r -s -p "The password of the .p12: " value; echo
    encoded "$file" | secret IOS_DIST_CERT_P12_BASE64
    printf '%s' "$value" | secret IOS_DIST_CERT_PASSWORD
  fi
fi

if wanted android "$(from_config android)" "Set the Android upload key?"; then
  command -v keytool > /dev/null || stop "keytool is missing (it comes with a JDK)."
  keystore="$HOME/app-keys/$(from_config id)/upload-keystore.jks"
  echo "An app on Google Play keeps its first upload key: if this one is there already, give that key."
  file_at "An upload key that exists (empty to use $keystore):"
  keystore="${file:-$keystore}"
  alias_name=upload
  if [[ -e "$keystore" ]]; then
    echo "Using $keystore; nothing is made."
    read -r -p "The key's alias [upload]: " value
    alias_name="${value:-upload}"
    read -r -s -p "The keystore's password: " STORE_PASSWORD; echo
    read -r -s -p "The key's password (empty if it is the same): " KEY_PASSWORD; echo
    KEY_PASSWORD="${KEY_PASSWORD:-$STORE_PASSWORD}"
    export STORE_PASSWORD KEY_PASSWORD
  else
    read -r -s -p "A password for the new key (12 characters or more): " STORE_PASSWORD; echo
    read -r -s -p "The same password again: " again; echo
    [[ "$STORE_PASSWORD" == "$again" ]] || stop "The two passwords differ."
    (( ${#STORE_PASSWORD} >= 12 )) || stop "Use 12 characters or more."
    KEY_PASSWORD="$STORE_PASSWORD" # PKCS12 keeps one password for both
    export STORE_PASSWORD KEY_PASSWORD
    mkdir -p "$(dirname "$keystore")"
    chmod 700 "$(dirname "$keystore")"
    # A comma separates the parts of a name, so one in the app's is escaped.
    name="$(from_config name)"
    keytool -genkeypair -keystore "$keystore" -storetype PKCS12 \
      -alias "$alias_name" -keyalg RSA -keysize 4096 -validity 10000 \
      -dname "CN=${name//,/\\,}" -storepass:env STORE_PASSWORD -keypass:env KEY_PASSWORD
    chmod 600 "$keystore"
    echo "Made $keystore."
  fi
  listing="$(keytool -J-Duser.language=en -list -v -keystore "$keystore" -alias "$alias_name" -storepass:env STORE_PASSWORD)" \
    || stop "keytool could not open $keystore with that alias and password."
  echo "$listing" | grep -E '^[[:space:]]*SHA(1|256):' || true
  encoded "$keystore" | secret ANDROID_KEYSTORE_BASE64
  printf '%s' "$STORE_PASSWORD" | secret ANDROID_KEYSTORE_PASSWORD
  printf '%s' "$alias_name" | secret ANDROID_KEY_ALIAS
  printf '%s' "$KEY_PASSWORD" | secret ANDROID_KEY_PASSWORD
  if [[ ! -e android/key.properties ]] && ask "Write android/key.properties too, for release builds on this machine?"; then
    git check-ignore -q android/key.properties || stop "git does not ignore android/key.properties, so it was not written."
    ( umask 077
      {
        echo "storeFile=$keystore"
        echo "storePassword=${STORE_PASSWORD//\\/\\\\}"
        echo "keyAlias=${alias_name//\\/\\\\}"
        echo "keyPassword=${KEY_PASSWORD//\\/\\\\}"
      } > android/key.properties )
    echo "  wrote android/key.properties"
  fi
  unset STORE_PASSWORD KEY_PASSWORD again
  echo "Keep $keystore and its password in a password manager."
fi

if wanted play "$(from_config android)" "Set Google Play's service account?"; then
  file_at "The service account's key (.json):"
  if [[ -n "$file" ]]; then
    python3 -c 'import json,sys; sys.exit(json.load(open(sys.argv[1])).get("type") != "service_account")' "$file" \
      || stop "$file is not a service account's key."
    secret PLAY_STORE_CREDENTIALS < "$file"
  fi
fi

if wanted files "$(from_config files)" "Set the files git does not hold?"; then
  files=()
  while IFS= read -r path; do
    [[ -n "$path" ]] || continue
    [[ -e "$path" ]] || stop "$path is in secret_files and not on this machine."
    files+=("$path")
  done <<< "$(python3 scripts/ci/config.py secret-files)"
  (( ${#files[@]} )) || stop "secret_files in .github/cicd.json names no file."
  # COPYFILE_DISABLE keeps macOS's own ._ files out of the archive.
  packed="$(COPYFILE_DISABLE=1 tar -cf - "${files[@]}" | gzip | base64 | tr -d '\n')"
  (( ${#packed} <= 48000 )) || stop "Packed, they are over the 48 KB a GitHub secret holds."
  printf '%s' "$packed" | secret CI_FILES_BASE64
fi

if wanted packages "$(grep -lE '^[[:space:]]+(url|git):.*(github\.com)' pubspec.yaml || true)" "Does pubspec.yaml name a private GitHub repository?"; then
  echo "A fine-grained token with Contents: read-only, on those repositories alone."
  read -r -s -p "The token: " value; echo
  if [[ -n "$value" ]]; then printf '%s' "$value" | secret PACKAGES_TOKEN; fi
fi

if wanted mail yes "Send e-mails about the runs?"; then
  read -r -p "Mail server [smtp.gmail.com]: " value
  printf '%s' "${value:-smtp.gmail.com}" | secret SMTP_SERVER
  read -r -p "Port [465]: " value
  printf '%s' "${value:-465}" | secret SMTP_PORT
  read -r -p "The address that sends: " value
  if [[ -n "$value" ]]; then printf '%s' "$value" | secret SMTP_USERNAME; fi
  echo "With Gmail, not the account's password: an app password of that same account"
  echo "(https://myaccount.google.com/apppasswords)."
  read -r -s -p "Its password: " value; echo
  if [[ -n "$value" ]]; then printf '%s' "${value// /}" | secret SMTP_PASSWORD; fi
  read -r -p "Who hears of a failed run (commas between addresses): " value
  if [[ -n "$value" ]]; then printf '%s' "$value" | secret NOTIFY_FAILURE_TO; fi
  read -r -p "Who hears of a published build (empty for nobody): " value
  if [[ -n "$value" ]]; then printf '%s' "$value" | secret NOTIFY_SUCCESS_TO; fi
fi

echo "Done. What is set: gh secret list --repo $repo"
