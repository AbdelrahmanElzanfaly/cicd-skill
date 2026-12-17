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

## How it works

The skill is a set of instructions for the agent plus scripts that do the exact
work, so the result is the same whoever runs it. A session goes through five
steps, and stops for your answer between them:

1. **Look.** `scripts/cicd.py detect` reads the project without changing it:
   the stack, the app's name and identifiers, Flutter and Java versions, native
   flavors, packages inside the repository, private packages, files git ignores
   that the build needs (such as `.env`), workflows already there, and anything
   that blocks publishing. For a Flutter app it also drafts the configuration.
2. **Ask.** One message: what it found, for you to correct; what it needs you to
   tell it (which flavors and branches, which platforms, the TestFlight group,
   the Google Play track); and what you will set yourself later (the keys, the
   steps on the stores' websites).
3. **Add.** It writes your answers into `.github/cicd.json`, shows what would
   change (`install --dry-run`), and on your word copies the files. A file of
   yours with the same name is never overwritten without your agreement.
4. **Check.** It validates the configuration, runs the same analysis and tests
   the runners will run, lints the workflows, and with Android builds a bundle
   signed by a throwaway key to prove the signing works.
5. **Hand over.** `scripts/cicd.py needs` lists the keys still missing, the
   steps on the websites and the one command to run in your terminal.

It never commits, pushes, starts a run or changes a website unless you say so,
and it never asks for a key in the chat.

### What a Flutter project gets

| File | What it does |
|---|---|
| `.github/workflows/checks.yml` | Analyzes and tests every pull request. Needs no keys |
| `.github/workflows/publish.yml` | Tests a flavor, builds it and sends it to TestFlight and Google Play's testing track |
| `.github/actions/setup-app/action.yml` | Installs Flutter, restores ignored files, fetches private packages |
| `.github/cicd.json` | The project's name, identifiers, flavors and options. The only file that differs between projects |
| `scripts/publish.sh` | Starts a publish run for a flavor |
| `scripts/setup_secrets.sh` | Asks for the keys in your terminal and stores them as GitHub secrets |
| `scripts/ci/*` | Analysis and tests, the security audit, signer check, tags, release notes |
| `ios/fastlane/*`, `android/fastlane/*` | The upload lanes |
| `android/app/release-signing.gradle` | Signs release builds with the upload key |
| `docs/publishing.md` | The project's own guide to all of the above |

An example `.github/cicd.json`, for one app with a `dev` flavor published from
`dev` to both stores:

```json
{
  "app_name": "My App",
  "flutter_version": "3.50.2",
  "java_version": "21",
  "analyze_args": "",
  "prepare": [],
  "packages": [],
  "secret_files": [".env"],
  "obfuscate": true,
  "audit": null,
  "flavors": {
    "dev": {
      "source": "origin/dev",
      "native_flavor": null,
      "build_args": ["--dart-define=FLAVOR=dev"],
      "ios": {"bundle_id": "com.example.myapp", "testflight_group": "Internal", "app_store_id": null},
      "android": {"application_id": "com.example.myapp", "track": "internal", "console_url": null}
    }
  }
}
```

Every key is explained in the project's `docs/publishing.md`. You can edit the
file by hand later; `python3 scripts/ci/config.py check` says whether it is right.

## Using it

### First time in a project

Open a new session in the project's folder and run the skill. Details are
optional; anything you leave out, it asks:

```text
/add-cicd
/add-cicd Flutter app, flavors dev and prod from the dev and main branches, iOS and Android
/add-cicd checks only for now
/add-cicd Node API, deploy to the staging server on every merge to dev
```

In Codex, write `$add-cicd` the same way. Answer its questions, let it add the
files, then review and commit them yourself or ask it to.

### Set the keys, once per project

In your own terminal, in the project, signed in with `gh` to an account that
administers the repository:

```sh
./scripts/setup_secrets.sh            # every part the project needs
./scripts/setup_secrets.sh android    # or one part: ios, android, play, files, packages, mail
```

It asks for each file and password with the input hidden, makes an Android
upload key if the app has none (kept in `~/app-keys/<application id>/`: back it
up), and stores everything as GitHub secrets. Running it again changes only what
you answer. The steps on App Store Connect and Google Play Console are listed by
the skill at the end, and in `docs/publishing.md`.

### Publish a build for testers

The workflows must be on the repository first (committed and pushed). Then:

```sh
./scripts/publish.sh dev           # the flavor's source branch
./scripts/publish.sh dev my-branch # or any branch, tag or commit
```

This moves the branch `publish/dev` to that commit, and the run starts: tests,
then iOS and Android side by side, each with the next build number from the
store, notes made of the commits since the last build, a tag, a GitHub
pre-release and, if set, an e-mail. Follow it on the repository's Actions tab.
A platform whose keys are missing is skipped with a warning.

### Pull requests

Nothing to do: `checks.yml` analyzes and tests every pull request.

### Change something later

Ask the skill (`/add-cicd add a prod flavor`, `/add-cicd turn on the audit`), or
edit `.github/cicd.json` yourself and run `config.py check`.

### Other stacks

For Node, Python, Go and others the skill has no ready-made files. It reads the
project's own commands (`package.json` scripts and so on) and writes a checks
workflow from them, then asks where and how the project is deployed (which
server or service, which branch to which environment, approvals, migrations,
health check, rollback) and writes the deployment from your answers. The guide
it follows is `skills/add-cicd/references/other-stacks.md`.

## Install

Requirements: Python 3.9+, Git, and Claude Code or Codex.

```sh
git clone https://github.com/AbdelrahmanElzanfaly/cicd-skill
cd cicd-skill
python3 install.py --user                # Claude Code: ~/.claude/skills/
python3 install.py --user --tool codex   # Codex: ~/.agents/skills/
```

Then open a new session in the project, not in this repository, and follow
[Using it](#using-it). To install into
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
