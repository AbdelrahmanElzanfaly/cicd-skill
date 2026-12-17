#!/usr/bin/env bash
# Publishes a flavor for testers by moving its branch, publish/<flavor>, to a
# commit. The Publish workflow then tests it, builds it and uploads it.
#
# Usage: ./scripts/publish.sh <flavor> [source-ref]
#   flavor      one of the flavors in .github/cicd.json
#   source-ref  any branch, tag or commit (the flavor's source when not given)

set -euo pipefail
cd "$(dirname "$0")/.."

(( $# >= 1 && $# <= 2 )) || { echo "Usage: $0 <flavor> [source-ref]" >&2; exit 1; }
flavor="$1"
source_ref="${2:-$(python3 scripts/ci/config.py source "$flavor")}"
branch="publish/$flavor"

git fetch origin --quiet
commit="$(git rev-parse --verify "$source_ref^{commit}")"

# GitHub starts a run only when the branch moves to a commit that has the workflow.
for file in .github/workflows/publish.yml .github/cicd.json; do
  git cat-file -e "$commit:$file" 2>/dev/null \
    || { echo "$source_ref has no $file, so it cannot be published." >&2; exit 1; }
done
if [[ "$(git ls-remote origin "refs/heads/$branch" | cut -f1)" == "$commit" ]]; then
  echo "$branch is already at ${commit:0:8}, so a push would not start a run." >&2
  echo "Run the last run of $branch again from the Actions tab instead." >&2
  exit 1
fi

echo "Publishing $flavor from $source_ref ($(git log -1 --format='%h %s' "$commit"))"
read -r -p "Continue? [y/N] " answer
[[ "$answer" =~ ^[Yy]$ ]] || { echo "Cancelled."; exit 1; }

git push origin "$commit:refs/heads/$branch" --force
echo "Started. Follow it on the repository's Actions tab, under Publish."
