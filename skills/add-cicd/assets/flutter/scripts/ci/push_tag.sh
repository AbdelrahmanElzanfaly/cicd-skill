#!/usr/bin/env bash
# Tag the published commit (GITHUB_SHA) through the GitHub API.
# Safe to re-run: a tag that already points at the same commit is kept.
#
# Usage: GH_TOKEN=... scripts/ci/push_tag.sh <tag>

set -euo pipefail

tag="${1:?Usage: $0 <tag>}"
sha="${GITHUB_SHA:?}"
repo="${GITHUB_REPOSITORY:?}"

# "+" must be escaped in the URL path; "/" must not.
if existing="$(gh api "repos/$repo/git/ref/tags/${tag//+/%2B}" --jq .object.sha 2>/dev/null)"; then
  if [[ "$existing" == "$sha" ]]; then
    echo "Tag $tag already points at $sha"
    exit 0
  fi
  echo "::error::Tag $tag already exists on another commit ($existing)."
  exit 1
fi

gh api "repos/$repo/git/refs" -f ref="refs/tags/$tag" -f sha="$sha" >/dev/null
echo "Tagged $sha as $tag"
