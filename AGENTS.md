# Maintaining the add-cicd skill

This repository distributes one skill, `add-cicd`, for Claude Code and Codex. It
is not an application. Write instructions, docs and reports in English. Work on
main unless the user asks otherwise, and push only when asked.

The skill serves any repository. Everything that differs between projects goes
in the project's `.github/cicd.json`: the files in `skills/add-cicd/assets/`
name no project, no company and no person, and are copied as they are. The
repository is public, so nothing in it may hold a key, a password, an address
or a project's name. No step of the skill may ask for, read or print a secret.

Use Python standard-library tooling for installation and packaging. Preserve an
existing installation unless replacement is asked for, and keep backups. Run
`python3 -m unittest discover -s tests -v` after any change; test installation
only in temporary locations, never in the user's own Claude or Codex folders.
After changing the Android signing, the lanes or the scripts, also try the skill
on a temporary copy of a real app, as the README says. Do not claim a live Claude
or Codex run, or a store upload, from these checks.
