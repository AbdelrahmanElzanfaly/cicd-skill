# Checks and publishing

Two workflows, and one file that says what is this project's own:

| File | What it does |
|---|---|
| `.github/workflows/checks.yml` | Analyzes and tests every pull request. Needs no keys. |
| `.github/workflows/publish.yml` | Tests a flavor, builds it and gives it to testers: TestFlight and Google Play's testing tracks. It never releases to the public. |
| `.github/cicd.json` | The app's name, identifiers, flavors and options. Nothing secret. |

## Publish a build

```bash
./scripts/publish.sh <flavor>          # from the flavor's source branch
./scripts/publish.sh <flavor> <ref>    # or from any branch, tag or commit
```

It force-moves the branch `publish/<flavor>` to that commit, which starts the
run. Once the workflow is on the default branch, **Run workflow** on the
Actions tab does the same. A newer run of a flavor replaces the older one.

1. **Setup** reads the flavor and looks for the keys. A platform without its
   keys is skipped with a warning; with neither, the run stops.
2. **Analyze & test** runs `scripts/ci/check.sh`, as a pull request does.
3. **Store checks & version** checks the TestFlight group and takes the
   pubspec's version, or the next patch when the App Store has closed it.
4. **iOS** and **Android** build side by side. Each build number is the highest
   in the store, or the pubspec's if higher, plus one.
5. The builds go to the testers with notes made of the commits since the last
   published build, and the commit is tagged
   `published/<flavor>/<ios|android>/<version>+<build>`.
6. **Release & notify** makes a GitHub pre-release and sends the e-mails.

## .github/cicd.json

| Key | Meaning |
|---|---|
| `app_name` | The name in e-mails and releases |
| `flutter_version`, `java_version` | What the runners install. Java 21 needs Gradle 8.5 or later |
| `analyze_args` | Extra arguments of `flutter analyze`, such as `--no-fatal-infos` |
| `prepare` | Commands to run after `flutter pub get`, such as `dart run build_runner build` |
| `packages` | Packages of this repository to analyze and test on their own: `path`, `analyze_args`, `test` |
| `secret_files` | Files the build needs and git does not hold, such as `.env` |
| `obfuscate` | Takes class and function names out of the published builds. Do not turn it on if the code depends on a class's name at run time |
| `audit` | `aegis_version` and `profile` of the security audit, or `null` for none |
| `flavors.<name>.source` | The branch it is published from |
| `flavors.<name>.native_flavor` | Its Gradle and Xcode flavor, or `null` |
| `flavors.<name>.build_args` | Extra arguments of `flutter build`, such as `--dart-define=FLAVOR=dev`. Never a secret: use `--dart-define-from-file` with a file in `secret_files` |
| `flavors.<name>.ios` | `bundle_id`, `testflight_group` and `app_store_id` (for links only), or `null` |
| `flavors.<name>.android` | `application_id`, `track` (`internal`, `alpha` or `beta`) and `console_url` (for links only), or `null` |

`python3 scripts/ci/config.py check` says what is wrong with it.

## One-time setup

### App Store Connect

1. The App ID and the app exist under the flavor's bundle id.
2. **TestFlight → Internal Testing**: a group named exactly as
   `testflight_group`, with its testers, and **automatic distribution** off
   for every internal group. The run stops until it is off.
3. An API key with the **App Manager** role (**Users and Access → Integrations
   → App Store Connect API**). It serves every app of the team.
4. An **Apple Distribution** certificate exported from Keychain Access as
   `.p12`, with a password. It serves every app of the team too. The run makes
   or downloads the provisioning profile itself.
5. `ITSAppUsesNonExemptEncryption` in `ios/Runner/Info.plist`, with the answer
   that is true of the app. Without it every build waits in App Store Connect
   as **Missing Compliance** and the run cannot give it to the group.

The run turns on push notifications, NFC reading and associated domains for the
App ID when the app's entitlements ask for them. Any other capability is turned
on in **Certificates, Identifiers & Profiles**, and the run says which.

The lane signs the target `Runner` alone. An app with extensions (a
notification service, a widget) needs a profile for each, which the lane has to
be extended for; until then it stops and names them.

### Google Play

1. The app exists in Play Console under the flavor's application id.
2. A service account in Google Cloud with a JSON key, and the **Google Play
   Android Developer API** turned on in its project. It needs no role there.
3. Play Console → **Users and permissions**: that account's address, with
   **View app information (read-only)** and **Release apps to testing
   tracks**, on this app. One account can serve several apps.
4. **Testing → Internal testing → Testers**: the testers' e-mail list. Google
   sends them nothing: give them the link on that page.
5. If the run says that Google Play wants the first app bundle by hand, download
   `android-aab` from that run and upload it in Play Console once.

Until the app's setup in Play Console is finished, Google takes only drafts:
the run leaves one, warns, and someone rolls it out there.

### GitHub secrets

Run it yourself, in a terminal. It asks for each key and shows no password:

```bash
./scripts/setup_secrets.sh
```

| Part | Secrets |
|---|---|
| `ios` | `ASC_KEY_ID`, `ASC_ISSUER_ID`, `ASC_KEY_P8_BASE64`, `IOS_DIST_CERT_P12_BASE64`, `IOS_DIST_CERT_PASSWORD` |
| `android` | `ANDROID_KEYSTORE_BASE64`, `ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_ALIAS`, `ANDROID_KEY_PASSWORD` |
| `play` | `PLAY_STORE_CREDENTIALS` |
| `files` | `CI_FILES_BASE64`: the files in `secret_files`, packed. Run it again when one changes |
| `packages` | `PACKAGES_TOKEN`: reads private GitHub repositories named in `pubspec.yaml` |
| `mail` | `SMTP_SERVER`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `NOTIFY_SUCCESS_TO`, `NOTIFY_FAILURE_TO` |

`packages`, `files` and `mail` are needed only where they apply. Without the
mail secrets a run publishes just the same and sends nothing.

### Android signing

The release is signed with the upload key that `android/key.properties` names.
git must ignore that file: the script writes it on a developer's machine and
the run on its runner. Google Play keeps an app's first upload key, so every
app has its own, and the same one for good. The run checks that the bundle is
signed by it before anything is uploaded.

## The security audit

With `audit` set, [aegis](https://pub.dev/packages/aegis) audits the source
before the builds, and each built app before its testers get it. The reports
are the artifacts `audit-source`, `audit-ipa` and `audit-aab`.

It only reports until its baseline is committed: `aegis-baseline.json` for the
source, `aegis-baseline-ipa.json` and `aegis-baseline-aab.json` for the built
apps. From then on a high or critical finding that is not in the baseline stops
that platform. To accept what is there now, after `flutter pub get`:

```bash
dart pub global activate aegis <aegis_version>
dart pub global run aegis . --no-pub-get --profile <profile> \
  --baseline aegis-baseline.json --update-baseline
```

For a built app add `--ipa <file>` or `--apk <file.aab>` and name its own
baseline.

## Obfuscated builds

With `obfuscate` on, a stack trace shows addresses. The run keeps what turns
them back into names for 90 days, as `ios-symbols` and `android-symbols`; only
the symbols of the very same build work:

```bash
flutter symbolize -i trace.txt -d app.ios-arm64.symbols
```
