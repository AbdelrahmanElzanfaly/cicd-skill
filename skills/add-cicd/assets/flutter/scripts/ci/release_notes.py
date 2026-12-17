#!/usr/bin/env python3
"""Build release notes from the commits since the last published build of a flavor on one platform.

The last published build is the published/<flavor>/<platform>/<version>+<build>
tag with the highest build number among the tags reachable from HEAD. Each
platform keeps its own tags, so a run that skips or fails one platform repeats
those changes in that platform's next notes.

Writes two files to --out:
    notes.md                full notes, for the GitHub Release and the e-mail
    notes_<platform>.txt    tester notes (TestFlight: 4000 characters, Google Play: 500)
"""

import argparse
import re
import subprocess
from pathlib import Path

FIRST_RUN_COMMITS = 20
STORE_LIMITS = {"ios": 4000, "android": 500}
CONVENTIONAL = re.compile(r"^(?P<type>[a-z]+)(?:\((?P<scope>[^)]+)\))?!?:\s*(?P<subject>.+)$")

# Sections shown to testers, in order. Commits that are not conventional go to "Changes".
TESTER_SECTIONS = {
    "feat": "Features",
    "fix": "Fixes",
    "perf": "Improvements",
    "refactor": "Improvements",
}
CHANGES = "Changes"
# Housekeeping commits: only in the full notes.
NOISE_TYPES = {"chore", "ci", "build", "docs", "test", "style", "revert"}
OTHER = "Other"
TESTER_TITLES = list(dict.fromkeys(TESTER_SECTIONS.values())) + [CHANGES]


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout.strip()


def build_number(tag):
    try:
        return int(tag.rsplit("+", 1)[1])
    except (IndexError, ValueError):
        return -1


def last_published_tag(flavor, platform):
    tags = git("tag", "--list", f"published/{flavor}/{platform}/*", "--merged", "HEAD").splitlines()
    return max(tags, key=build_number) if tags else None


def commit_subjects(since_tag):
    if since_tag:
        return git("log", "--no-merges", "--pretty=format:%s", f"{since_tag}..HEAD").splitlines()
    return git("log", "--no-merges", f"-{FIRST_RUN_COMMITS}", "--pretty=format:%s").splitlines()


def group(subjects):
    sections = {}
    for subject in subjects:
        match = CONVENTIONAL.match(subject)
        if match:
            kind = match["type"]
            title = TESTER_SECTIONS.get(kind) or (OTHER if kind in NOISE_TYPES else CHANGES)
            line = f"{match['scope']}: {match['subject']}" if match["scope"] else match["subject"]
        else:
            title, line = CHANGES, subject
        bucket = sections.setdefault(title, [])
        if line not in bucket:
            bucket.append(line)
    return sections


def render(header, sections, titles):
    lines = [header]
    for title in titles:
        if sections.get(title):
            lines += ["", title] + [f"- {item}" for item in sections[title]]
    return "\n".join(lines)


def truncate(text, limit):
    if len(text) <= limit:
        return text
    suffix = "\n…and more"
    cut = text[: limit - len(suffix)]
    # Drop the partial last line so no item is cut in the middle.
    if "\n" in cut:
        cut = cut[: cut.rindex("\n")]
    return cut.rstrip() + suffix


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--flavor", required=True)
    parser.add_argument("--platform", required=True, choices=sorted(STORE_LIMITS))
    parser.add_argument("--version", required=True)
    parser.add_argument("--build", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    tag = last_published_tag(args.flavor, args.platform)
    subjects = commit_subjects(tag)
    sections = group(subjects)
    # Flavors can share one store app, so the notes always start with the flavor.
    header = f"{args.flavor.capitalize()} build {args.version} ({args.build})"

    title = f"{header} · {'iOS' if args.platform == 'ios' else 'Android'}"
    since = f"Changes since {tag}" if tag else f"Last {FIRST_RUN_COMMITS} commits (first published build)"
    if not subjects:
        full = f"## {title}\n\nNo new commits since {tag}."
        tester = f"{header}\n\nNo new changes."
    else:
        full = render(f"## {title}\n\n_{since}_", sections, TESTER_TITLES + [OTHER])
        full = re.sub(rf"^({'|'.join(TESTER_TITLES + [OTHER])})$", r"### \1", full, flags=re.M)
        tester = render(header, sections, TESTER_TITLES)
        if tester == header:
            tester = f"{header}\n\nInternal improvements."

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "notes.md").write_text(full + "\n")
    (out / f"notes_{args.platform}.txt").write_text(truncate(tester, STORE_LIMITS[args.platform]))
    print(full)


if __name__ == "__main__":
    main()
