---
name: add-cicd
description: Add CI/CD to any repository - inspect the project, tell the user what is needed, and once they give it add the workflows. Flutter apps get checks on every pull request plus publishing to TestFlight and Google Play's testing tracks, ready made; other stacks (Node, Python, Go and so on) get checks and a deployment to the place the user names. Use when the user asks to add, set up, copy or update CI/CD, GitHub Actions, a pipeline, automatic builds, or publishing for testers in a project.
---

# Add CI/CD to a project

Invocation details: $ARGUMENTS

If the line above shows a placeholder instead of details, or nothing, the
details are in the user's latest message.

The same steps serve every repository: look, ask for what is missing, show the
plan, add, check, hand over. Work in the user's target repository, not in this
skill's folder. Follow that repository's AGENTS.md or CLAUDE.md where it differs,
and speak the user's language. `<skill>` below is the folder of this file.

It is the same in Claude Code (`/add-cicd`) and Codex (`$add-cicd`). Where the
agent runs in a sandbox, `gh` and the network may be closed to the scripts:
`needs` then says it could not see which secrets are set, and the rest works
offline. Ask before anything that would need the sandbox opened.

## Rules

- **Never ask for a secret in the chat, and never open, print or set one.**
  Keys, passwords, tokens, `.p8`, `.p12`, keystores and service account files
  are given by the user to `scripts/setup_secrets.sh`, in their own terminal.
  If one is pasted in the chat, do not use it: say that it should be replaced.
- Do not guess identifiers, store numbers, group names, branches or where a
  project is deployed. Detected values are proposals the user confirms.
- Ask once, in one list, and only for what the project does not answer.
- Change files in the working tree only. Commit, push, open a pull request,
  start a run or change anything on a website only when the user says so.
- Publishing is for testers. Do not add a release to the public stores.

## 1. Look

Check `git status` and keep the user's changes. Then:

```sh
python3 <skill>/scripts/cicd.py detect <project> --out <temporary file>
```

It prints what the project is, notes, questions and, for a Flutter app, a
proposed configuration, which it also writes to the file (leave `--out` away for
other stacks). Read the files behind anything that looks wrong. `STOP` in a note
is a blocker: settle it first. If `workflows` is not empty, read them: say what
they do already, and do not add a second workflow for the same job.

For `kind` other than `flutter`, go on with
[references/other-stacks.md](references/other-stacks.md).

## 2. Ask for what is missing

Tell the user, in one message:

1. **What you found**: the app, its identifiers, flavors, Flutter version and
   packages, for them to correct.
2. **What you need them to tell you**: the `ask` list of the report, without
   what the request or the project answers already, each with your proposal.
3. **What they will set themselves later**: the keys by name, and the steps on
   the stores' websites. Say that the same Apple key and certificate serve every
   app of one Apple team, and one Google service account can serve several apps,
   so a second project reuses them; each Android app has an upload key of its
   own, and one that is on Google Play already must keep the key it has.

Wait for the answers. A user without a store ready can start with one platform
or with the checks alone: the publishing waits, and nothing breaks.

## 3. Show the plan, then add

Write the answers into the configuration; every key is explained in
`<skill>/assets/flutter/docs/publishing.md`. Keep only the flavors and platforms
the user chose (`null` for a platform left out). `flutter build` must build what
testers should get: when the code reads `FLAVOR` or another `--dart-define`, see
what a release build does without it. Then:

```sh
python3 <skill>/scripts/cicd.py install <project> --config <file> --dry-run
```

Show what would change and, on the user's word (asking for the work is that word
when nothing is replaced), run it without `--dry-run`. It writes nothing when the
project has a file of the same name with other content: compare the two, and use
`--replace` only when the user agrees to lose theirs.

For checks alone add `--checks-only`: no keys are needed, and a later install
without it adds the publishing.

Add `ITSAppUsesNonExemptEncryption` to `ios/Runner/Info.plist` only with the
user's own answer.

## 4. Check

```sh
python3 scripts/ci/config.py check
scripts/ci/check.sh
```

`check.sh` is what the runners run, so what fails here fails there. An old
project may have analyzer infos or failing tests: show them, and let the user
choose between fixing them and an exception in the configuration (`analyze_args`,
a package's `test`). Never weaken the checks silently. Run `actionlint` if it is
installed. With Android in, build a bundle signed by a throwaway key when the
machine can (`flutter build appbundle --release` with the flavor's `build-args`
and an `android/key.properties` of yours), check it with
`scripts/ci/check_signer.sh`, and delete the key and the file after. If the user
has an `android/key.properties`, leave it, and skip this.

## 5. Hand over

```sh
python3 <skill>/scripts/cicd.py needs <project>
```

It lists the keys still to set, the steps on the websites and the values still
to tell you. Give the user that list in order, with the one command to run in
their terminal. Report what was added, what was checked and what was not: signing
for Apple and both uploads are proven only by a first real run. After the user
has set the keys and asks for it, publish with `./scripts/publish.sh <flavor>`
and follow the run; when it fails, read its log and fix the cause.

## Updating a project that has it

With `already_added` true, keep the project's `.github/cicd.json` as the
configuration and install again from it with `--replace`. Read the diff: a
change the project made to one of these files on purpose stays.
