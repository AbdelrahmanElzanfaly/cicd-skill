# Projects that are not Flutter apps

There is no ready-made set of files here: the checks are written from the
project's own commands, and the deployment from where the user says it goes. The
order and the rules of SKILL.md stay: look, ask once, plan, add, check, hand
over.

## Checks

Read the project's own scripts (`facts.scripts` of the report, a Makefile, the
README, the CI of a sister project) and run exactly those that exist: install
from the lock file, lint, types, tests, build. Do not add a tool the project
does not use. Find out whether the tests need a database or another service, and
give them one with `services:`. Keep the workflow in this shape, here for Node
with npm:

```yaml
name: Checks

on:
  pull_request:
  workflow_dispatch:

concurrency:
  group: checks-${{ github.event.pull_request.number || github.ref }}
  cancel-in-progress: true

permissions:
  contents: read

jobs:
  check:
    name: Lint, test & build
    runs-on: ubuntu-latest
    timeout-minutes: 20
    steps:
      - name: Checkout
        uses: actions/checkout@v4
        with:
          persist-credentials: false

      - name: Set up Node
        uses: actions/setup-node@v4
        with:
          node-version-file: .nvmrc
          cache: npm

      - name: Install
        run: npm ci

      - name: Lint
        run: npm run lint

      - name: Test
        run: npm test

      - name: Build
        run: npm run build
```

- pnpm: `pnpm/action-setup@v4` before `setup-node`, `cache: pnpm`,
  `pnpm install --frozen-lockfile`. Yarn: `cache: yarn` and its frozen install.
- No `.nvmrc`: give `node-version` the version of `engines` or of the Dockerfile.
- A script that fixes files (`lint --fix`) or watches is not a check: find or
  propose the one that only reports.
- Python: `actions/setup-python@v5` with the project's version and its lock
  file. Go: `actions/setup-go@v5` with `go-version-file: go.mod`,
  `go vet ./...`, `go test ./...`.

Run the same commands locally before handing over.

## What to ask before a deployment

Never infer these from a file name:

1. Where does it run: a server over SSH, a container registry with a cluster or
   another repository that deploys (GitOps), a cloud service, static hosting?
2. Who deploys it today, and how? If something does already, extend that.
3. Which branch goes to which environment, and which of them waits for a
   person's approval?
4. Are there database migrations, and who runs them, before or after?
5. How does one see that it is up (a health address), and how does one go back?

## How to write it

- A workflow of its own, started by the branch the user named, after the checks
  have passed on the same commit.
- One GitHub environment for each place, with its secrets and, for production,
  required reviewers. Prefer the cloud's OIDC sign-in to a long-lived key.
- Build once, name the result after the commit's SHA, and deploy that one to
  every environment. Never only `latest`.
- `concurrency` by environment, without cancelling a deployment under way.
- Read-only `permissions`, with more only on the job that needs it.
- The last step asks the health address, and the run fails if it does not
  answer. Say in the project's docs how to go back to the version before.
- Secrets: give the user the names and where each comes from, and a
  `gh secret set <NAME> --env <environment>` for each, to run themselves. With
  no value on the command line it asks for it and shows nothing.

A deployment is proven by its first real run, which the user starts.
