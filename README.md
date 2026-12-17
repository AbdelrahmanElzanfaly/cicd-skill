# add-cicd

A skill for Claude Code and Codex that adds CI/CD to any repository. Open a
session in the project and run `/add-cicd` (`$add-cicd` in Codex). It looks at
the project, tells you what it needs, and once you answer adds the workflows.

- **A Flutter app** gets ready-made GitHub Actions: analysis and tests on every
  pull request, and publishing for testers to TestFlight and Google Play's
  testing tracks, with build numbers, release notes, an optional security audit
  ([aegis](https://pub.dev/packages/aegis)) and optional e-mails. Native
  flavors, packages inside the repository, private packages and files git
  ignores are covered. All that differs between projects is in one file,
  `.github/cicd.json`, so the workflows are the same everywhere and are updated
  by running the skill again. `--checks-only` starts without stores or keys.
- **Any other stack** (Node, Python, Go and so on) gets checks made of its own
  commands, and a deployment written from your answers to where and how it runs.

Keys never pass through the chat: the skill adds `scripts/setup_secrets.sh` to
the project, which asks for them in your own terminal and puts them in the
repository's GitHub secrets. Publishing never releases to the public stores.

## Install

Requirements: Python 3.9+, Git, and Claude Code or Codex.

```sh
git clone https://github.com/AbdelrahmanElzanfaly/cicd-skill
cd cicd-skill
python3 install.py --user                # Claude Code: ~/.claude/skills/
python3 install.py --user --tool codex   # Codex: ~/.agents/skills/
```

Then open a new session in the project, not in this repository. To install into
one project only, shared through its own repository:

```sh
python3 install.py --project /path/to/project                # .claude/skills/
python3 install.py --project /path/to/project --tool codex   # .agents/skills/
```

## Update

```sh
git pull --ff-only
python3 install.py --user --replace
python3 install.py --user --tool codex --replace
```

An identical installation is left untouched. A different one is refused unless
`--replace` is given, and is then backed up under `skills-backups/` beside the
skills folder. `--dry-run` shows what would change. To uninstall, remove the
`add-cicd` folder from the skills folder.

To bring a project that already has the workflows up to date, run the skill in it
again: it installs from the project's own `.github/cicd.json`.

## What a Flutter project needs

| Where | What |
|---|---|
| App Store Connect | The app, an internal TestFlight group, an API key with the App Manager role, an Apple Distribution certificate as `.p12` |
| Google Play | The app, its testers, and a service account allowed to release to testing tracks |
| GitHub | The secrets, set by `scripts/setup_secrets.sh` |

One Apple key and certificate serve every app of an Apple team, and one Google
service account can serve several apps. Each Android app has its own upload key.
The full list, with every secret, is in `skills/add-cicd/assets/flutter/docs/publishing.md`,
which the skill copies into the project as `docs/publishing.md`.

Known limit: the iOS lane signs the `Runner` target alone, so an app with
extensions (a notification service, a widget) is refused until the lane is
extended.

## ZIP download

```sh
python3 package_skills.py
```

writes `dist/add-cicd.zip`. Extract its `add-cicd` folder into a skills folder
for a manual installation.

## Maintenance

```sh
python3 -m unittest discover -s tests -v
```

The tests install the skill into small projects in temporary folders, and run
`actionlint` and `shellcheck` over its files when they are installed. They do
not prove a live run: after changing the Android signing, the lanes or the
scripts, also install the skill into a temporary copy of a real app, run
`scripts/ci/check.sh`, build a bundle signed by a throwaway key and check it with
`scripts/ci/check_signer.sh`. Uploads to the stores are proven only by a real
run.
