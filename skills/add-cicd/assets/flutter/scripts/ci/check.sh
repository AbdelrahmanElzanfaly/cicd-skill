#!/usr/bin/env bash
# Analyzes and tests the app and the packages .github/cicd.json names, as both
# workflows do. It goes through all of them and fails at the end, so one run
# shows everything that is wrong. Runs on a developer's machine as well.

set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1

config() { python3 scripts/ci/config.py "$@"; }
config check || exit 1

failed=()
output="$PWD/test-output.txt"
: > "$output"

# analyze_and_test <name> <analyze arguments> <true|false: run the tests>
analyze_and_test() {
  local name="$1" test="$3"
  local -a arguments=()
  read -r -a arguments <<< "$2"
  echo "== $name: analyze"
  flutter analyze ${arguments[@]+"${arguments[@]}"} || failed+=("$name: analyze")
  if [[ "$test" != true ]]; then
    echo "== $name: no tests to run"
  else
    echo "== $name: test"
    flutter test --reporter expanded 2>&1 | tee -a "$output" || failed+=("$name: test")
  fi
}

analyze_args="$(python3 -c 'import json; print(json.load(open(".github/cicd.json")).get("analyze_args", ""))')"
has_tests=false
if [[ -n "$(find test -name '*_test.dart' -print -quit 2>/dev/null)" ]]; then has_tests=true; fi
analyze_and_test app "$analyze_args" "$has_tests"

while IFS='|' read -r path arguments test; do
  [[ -n "$path" ]] || continue
  if ! pushd "$path" > /dev/null; then failed+=("$path: not here"); continue; fi
  if flutter pub get; then
    analyze_and_test "$path" "$arguments" "$test"
  else
    failed+=("$path: pub get")
  fi
  popd > /dev/null || exit 1
done <<< "$(config packages)"

if (( ${#failed[@]} )); then
  printf '::error::Failed: %s\n' "${failed[@]}"
  exit 1
fi
echo "Everything passed."
