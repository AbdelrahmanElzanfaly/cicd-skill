#!/usr/bin/env bash
# Audits the source, or the source and a built app, with aegis
# (https://pub.dev/packages/aegis), and keeps the report in build/aegis/.
#
# Usage: scripts/ci/audit.sh source
#        scripts/ci/audit.sh ipa <file.ipa>
#        scripts/ci/audit.sh aab <file.aab>
#
# Without a baseline the audit only reports. Once aegis-baseline.json (source),
# aegis-baseline-ipa.json or aegis-baseline-aab.json is committed, a high or
# critical finding that is not in it fails the job (docs/publishing.md).

set -euo pipefail

kind="${1:?Usage: $0 source|ipa|aab [file]}"
file="${2:-}"
baseline="aegis-baseline-$kind.json"
artifact=()
case "$kind" in
  source) baseline="aegis-baseline.json" ;;
  ipa) artifact=(--ipa "$file") ;;
  aab) artifact=(--apk "$file") ;; # aegis takes an app bundle through --apk
  *) echo "Unknown audit '$kind'." >&2; exit 1 ;;
esac
if [[ "$kind" != source && ! -f "$file" ]]; then
  echo "::error::There is no file to audit: '$file'."
  exit 1
fi

read_audit() { python3 -c 'import json,sys; print(json.load(open(".github/cicd.json"))["audit"][sys.argv[1]])' "$1"; }
version="$(read_audit aegis_version)"
profile="$(read_audit profile)"

policy=()
if [[ -f "$baseline" ]]; then
  policy=(--baseline "$baseline" --fail-on high)
else
  echo "::notice::$baseline is not here: the audit reports and stops nothing."
fi

dart pub global activate aegis "$version"
status=0
dart pub global run aegis . --no-pub-get --profile "$profile" \
  ${artifact[@]+"${artifact[@]}"} ${policy[@]+"${policy[@]}"} \
  -f console,md,json,html -o "build/aegis/$kind" || status=$?
if [[ -n "${GITHUB_STEP_SUMMARY:-}" && -f "build/aegis/$kind.md" ]]; then
  cat "build/aegis/$kind.md" >> "$GITHUB_STEP_SUMMARY"
fi
exit "$status"
