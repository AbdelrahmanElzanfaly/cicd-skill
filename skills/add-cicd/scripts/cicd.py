#!/usr/bin/env python3
"""Looks at a project, says what is missing, and adds the Flutter workflows to it.

    cicd.py detect <project> [--out <file>]    what the project is, a proposed
                                               configuration and what to ask
    cicd.py install <project> --config <file>  writes the workflows, scripts and
            [--dry-run] [--replace]            configuration into the project;
            [--checks-only]                    with the last, no publishing yet
    cicd.py needs <project>                    what is still to be given, set or
                                               done on the stores' websites

It changes files in the project's folder only: it commits and pushes nothing,
and reads no secret's value.
"""

import argparse
import importlib.util
import json
import plistlib
import re
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # nothing is left in the skill's own folder
ASSETS = Path(__file__).resolve().parents[1] / "assets" / "flutter"
spec = importlib.util.spec_from_file_location("cicd_config", ASSETS / "scripts" / "ci" / "config.py")
project_config = importlib.util.module_from_spec(spec)
spec.loader.exec_module(project_config)

CONFIG = project_config.FILE
SIGNING = "release-signing.gradle"
AEGIS_VERSION = "2.0.1"
GENERATED = re.compile(r"\.(g|freezed|config|gr|mocks)\.dart$")
# What a build often needs and git often ignores. Keys are never among them.
OUTSIDE_GIT = re.compile(r"(^|/)(\.env[^/]*|google-services\.json|GoogleService-Info\.plist|firebase_options[^/]*\.dart)$")
SECRETS = {
    "ios": ["ASC_KEY_ID", "ASC_ISSUER_ID", "ASC_KEY_P8_BASE64", "IOS_DIST_CERT_P12_BASE64", "IOS_DIST_CERT_PASSWORD"],
    "android": ["ANDROID_KEYSTORE_BASE64", "ANDROID_KEYSTORE_PASSWORD", "ANDROID_KEY_ALIAS", "ANDROID_KEY_PASSWORD"],
    "play": ["PLAY_STORE_CREDENTIALS"],
    "files": ["CI_FILES_BASE64"],
    "packages": ["PACKAGES_TOKEN"],
}


# What only the publishing uses.
PUBLISHING = re.compile(r"^(ios|android)/|/publish(ing)?\.|/(audit|check_signer|push_tag)\.sh$|/release_notes\.py$")


class Refusal(Exception):
    """Why nothing was done."""


def run(project, *command):
    """The command's output, or None when it fails or is not installed."""
    try:
        result = subprocess.run(command, cwd=project, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def read(path):
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""


def tracked(project, *patterns):
    return (run(project, "git", "ls-files", *patterns) or "").splitlines()


def gradle_file(project):
    for name in ("build.gradle.kts", "build.gradle"):
        if (project / "android" / "app" / name).is_file():
            return project / "android" / "app" / name
    return None


def without_comments(gradle):
    return re.sub(r"/\*.*?\*/|(?<!:)//[^\n]*", "", gradle, flags=re.S)


def signs_by_key_properties(gradle):
    """Whether the build file already signs the release from key.properties, by
    the names Flutter's own guide gives its lines."""
    text = without_comments(gradle)
    return "key.properties" in text and "signingConfigs" in text and all(
        re.search(rf"[\"']{name}[\"']", text) for name in ("storeFile", "storePassword", "keyAlias", "keyPassword")
    )


def block(text, name):
    """What is between the braces of the first block of that name."""
    start = re.search(rf"\b{name}\s*\{{", text)
    if not start:
        return ""
    depth = 1
    for index in range(start.end(), len(text)):
        depth += {"{": 1, "}": -1}.get(text[index], 0)
        if depth == 0:
            return text[start.end():index]
    return ""


def android_flavors(gradle):
    """Application ids by native flavor; the key None is the app without one."""
    text = without_comments(gradle)
    identifier = re.search(r"\bapplicationId\s*=?\s*[\"']([^\"']+)", block(text, "defaultConfig"))
    base = identifier.group(1) if identifier else None
    flavors = {}
    inner = block(text, "productFlavors")
    for match in re.finditer(r"(?:(?:create|register)\(\s*[\"'](\w+)[\"']\s*\)|^\s*(\w+))\s*\{", inner, flags=re.M):
        name = match.group(1) or match.group(2)
        body = block(inner[match.start():], r"(?:create|register)\(\s*[\"']" + name + r"[\"']\s*\)" if match.group(1) else name)
        own = re.search(r"\bapplicationId\s*=?\s*[\"']([^\"']+)", body)
        suffix = re.search(r"\bapplicationIdSuffix\s*=?\s*[\"']([^\"']+)", body)
        flavors[name] = own.group(1) if own else (base + suffix.group(1) if base and suffix else base)
    return flavors or {None: base}


def ios_flavors(pbxproj):
    """Bundle ids by native flavor, from the Release configurations."""
    found = {}
    for settings, name in re.findall(
        r"isa = XCBuildConfiguration;.*?buildSettings = \{(.*?)\n\t\t\t\};\s*name = \"?([^\";]+)\"?;", pbxproj, flags=re.S
    ):
        identifier = re.search(r"PRODUCT_BUNDLE_IDENTIFIER = \"?([^\";]+)\"?;", settings)
        if not identifier or "Tests" in identifier.group(1) or not re.match(r"Release(-|$)", name):
            continue
        flavor = name[len("Release-"):] or None
        # An extension's identifier starts with the app's: the app's is shorter.
        if flavor not in found or len(identifier.group(1)) < len(found[flavor]):
            found[flavor] = identifier.group(1)
    native = {name: value for name, value in found.items() if name}
    return native or found


def flutter_version(project):
    """The version and where it was read."""
    exact = re.compile(r"\d+\.\d+\.\d+([-+.][\w.-]+)?")
    candidates = []
    for name, key in ((".fvmrc", "flutter"), (".fvm/fvm_config.json", "flutterSdkVersion")):
        try:
            candidates.append((str(json.loads(read(project / name) or "{}").get(key, "")), name))
        except ValueError:
            pass
    candidates.append((read(project / ".flutter-version").strip(), ".flutter-version"))
    pinned = re.search(r"^environment:\n(?:[ \t]+.*\n)*?[ \t]+flutter:[ \t]*[\"']?([\w.+-]+)", read(project / "pubspec.yaml"), flags=re.M)
    if pinned:
        candidates.append((pinned.group(1), "pubspec.yaml"))
    for version, source in candidates:
        if exact.fullmatch(version):
            return version, source
    try:
        local = json.loads(run(project, "flutter", "--version", "--machine") or "{}")
    except ValueError:
        local = {}
    return local.get("frameworkVersion"), "the Flutter on this machine"


def source_branch(project):
    branches = (run(project, "git", "branch", "-r", "--format=%(refname:short)") or "").splitlines()
    for name in ("origin/dev", "origin/develop"):
        if name in branches:
            return name
    head = run(project, "git", "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    return head or ("origin/master" if "origin/master" in branches else "origin/main")


def detect_flutter(project):
    notes, questions = [], []
    pubspec = read(project / "pubspec.yaml")
    sources = {path: read(path) for path in sorted((project / "lib").rglob("*.dart"))}
    code = "\n".join(sources.values())
    # The packages of the repository are in the build too.
    packaged = "\n".join(read(project / path) for path in tracked(project, "*.dart") if re.search(r"^(?!lib/).+/lib/", path))
    everything = code + "\n" + packaged
    manifest = read(project / "android/app/src/main/AndroidManifest.xml")
    try:
        info = plistlib.loads((project / "ios/Runner/Info.plist").read_bytes())
    except (OSError, plistlib.InvalidFileException, ValueError):
        info = {}

    # The name on the phone, else the package's.
    label = re.search(r"android:label=\"([^\"@$]+)\"", manifest)
    display = info.get("CFBundleDisplayName", "")
    package = re.search(r"^name:\s*(\S+)", pubspec, flags=re.M)
    app_name = (
        display if display and "$" not in display
        else label.group(1) if label
        else package.group(1).replace("_", " ").title() if package else project.name
    )

    version, where = flutter_version(project)
    if version:
        notes.append(f"Flutter {version}, read from {where}.")
    else:
        questions.append("Which exact Flutter version does the project build with?")

    gradle_path = gradle_file(project)
    gradle = read(gradle_path) if gradle_path else ""
    wrapper = re.search(r"gradle-(\d+)\.(\d+)", read(project / "android/gradle/wrapper/gradle-wrapper.properties"))
    java = "17" if wrapper and (int(wrapper.group(1)), int(wrapper.group(2))) < (8, 5) else "21"

    pbxproj = read(project / "ios/Runner.xcodeproj/project.pbxproj")
    android = android_flavors(gradle) if gradle_path else {}
    ios = ios_flavors(pbxproj) if pbxproj else {}
    extensions = len(re.findall(r'productType = "com\.apple\.product-type\.app-extension', pbxproj))
    if extensions:
        notes.append(
            f"STOP for iOS: the app has {extensions} extension(s), and the lane signs Runner alone. "
            "Extend ios/fastlane/Fastfile with a profile for each, or leave ios out for now."
        )
    if info and "ITSAppUsesNonExemptEncryption" not in info:
        questions.append(
            "ios/Runner/Info.plist has no ITSAppUsesNonExemptEncryption. Does the app use encryption beyond what the "
            "system offers (HTTPS is exempt)? It is the owner's declaration to Apple: ask, never assume."
        )

    native = sorted({name for name in (*android, *ios) if name})
    reads_flavor = re.search(r"fromEnvironment\(\s*['\"]FLAVOR['\"]", everything)
    flavors = {}
    for name in native or ["dev"]:
        key = name if native else None
        arguments = []
        if native and (project / "lib" / f"main_{name}.dart").is_file():
            arguments = ["-t", f"lib/main_{name}.dart"]
        elif reads_flavor:
            arguments = [f"--dart-define=FLAVOR={name}"]
        bundle_id, application_id = ios.get(key), android.get(key)
        flavors[name.lower().replace("_", "-")] = {
            "source": source_branch(project),
            "native_flavor": key,
            "build_args": arguments,
            "ios": {"bundle_id": bundle_id, "app_store_id": None, "testflight_group": name.capitalize()} if bundle_id else None,
            "android": {"application_id": application_id, "track": "internal", "console_url": None} if application_id else None,
        }
    for identifier in sorted({value for value in (*android.values(), *ios.values()) if value}):
        if identifier.startswith("com.example"):
            notes.append(f"STOP: {identifier} is Flutter's placeholder. The stores refuse it: the app needs its own identifier first.")
        if "$" in identifier:
            notes.append(f"{identifier} holds a build variable: write the identifier it becomes.")
    if native:
        questions.append(f"The project has native flavors ({', '.join(native)}). Which of them go to testers from here?")
    else:
        questions.append("What is the flavor that goes to testers called (dev is proposed), and from which branch?")

    names = sorted(set(re.findall(r"fromEnvironment\(\s*['\"]([^'\"]+)", everything)))
    if names:
        notes.append(f"The code reads --dart-define values: {', '.join(names)}. Check that build_args gives what a tester's build needs.")

    prepare = []
    if re.search(r"^\s+build_runner:", pubspec, flags=re.M):
        generated = {path.name for path in sources if GENERATED.search(path.name)} | {
            Path(path).name for path in re.findall(r"(?:part|import|export)\s+'([^']+)'", code) if GENERATED.search(path)
        }
        held = {Path(path).name for path in tracked(project, "lib") if GENERATED.search(path)}
        if generated - held:
            prepare.append("dart run build_runner build --delete-conflicting-outputs")
            notes.append("git does not hold the generated Dart files, so the runners make them.")

    ignored = (run(project, "git", "ls-files", "--others", "--ignored", "--exclude-standard") or "").splitlines()
    secret_files = [
        path for path in ignored
        if OUTSIDE_GIT.search(path) and not re.search(r"(^|/)(build|Pods|\.dart_tool|\.symlinks|ephemeral)/", path)
    ]
    if secret_files:
        notes.append(f"git ignores files a build may need: {', '.join(secret_files)}. Keep in secret_files those it does.")

    packages = []
    for path in sorted(tracked(project, "*/pubspec.yaml")):
        folder = Path(path).parent
        if re.search(r"(^|/)(example|ios|android|build|bricks|hooks|tool|__brick__)(/|$)", folder.as_posix()) or "{{" in path:
            continue
        has_tests = any((project / folder / "test").rglob("*_test.dart")) if (project / folder / "test").is_dir() else False
        packages.append({"path": folder.as_posix(), "analyze_args": "", "test": has_tests})

    if re.search(r"^\s+(url|git):.*github\.com", pubspec, flags=re.M):
        notes.append("pubspec.yaml names packages on GitHub: if one is private, the runs need PACKAGES_TOKEN.")
    names_types = re.search(r"runtimeType\.toString\(\)|\$runtimeType|\$\{[^}]*runtimeType", everything)
    if names_types:
        notes.append("The code writes a class's name (runtimeType), so obfuscate stays off until someone checks that nothing depends on it.")
    if gradle_path:
        if signs_by_key_properties(gradle):
            notes.append("The release is already signed from android/key.properties: its build file stays as it is.")
        else:
            notes.append(f"The release is not signed from android/key.properties: install adds {SIGNING} and one line that applies it.")
    if not any((project / "test").rglob("*_test.dart")):
        notes.append("The app has no tests: the checks will only analyze it.")
    questions += [
        "Which platforms: iOS on TestFlight, Android on Google Play, or both?",
        "Is each app there in App Store Connect and Play Console already, and what is its TestFlight group called?",
        "Should a security audit (aegis) run too, and should e-mails say how a run went? Both are optional.",
    ]
    config = {
        "app_name": app_name,
        "flutter_version": version or "",
        "java_version": java,
        "analyze_args": "",
        "prepare": prepare,
        "packages": packages,
        "secret_files": secret_files,
        "obfuscate": not names_types,
        "audit": None,
        "flavors": flavors,
    }
    return config, notes, questions


def detect_other(project):
    """A short description of a project that is not a Flutter app."""
    facts = {"files": sorted(path.name for path in project.iterdir() if path.name != ".git")[:60]}
    if (project / "package.json").is_file():
        try:
            manifest = json.loads(read(project / "package.json"))
        except ValueError:
            manifest = {}
        locks = {"pnpm-lock.yaml": "pnpm", "yarn.lock": "yarn", "bun.lock": "bun", "bun.lockb": "bun", "package-lock.json": "npm"}
        facts.update({
            "package_managers": [tool for lock, tool in locks.items() if (project / lock).is_file()],
            "node": read(project / ".nvmrc").strip() or read(project / ".node-version").strip() or manifest.get("engines", {}).get("node"),
            "scripts": manifest.get("scripts", {}),
        })
        return "node", facts
    for name, kind in (("pyproject.toml", "python"), ("requirements.txt", "python"), ("go.mod", "go"), ("Cargo.toml", "rust"),
                       ("pom.xml", "java"), ("build.gradle", "java"), ("build.gradle.kts", "java"), ("composer.json", "php")):
        if (project / name).is_file():
            return kind, facts
    return "unknown", facts


def detect(project):
    report = {
        "project": str(project),
        "repository": run(project, "git", "remote", "get-url", "origin"),
        "workflows": sorted(path.name for path in (project / ".github/workflows").glob("*.y*ml")),
        "already_added": (project / CONFIG).is_file(),
    }
    # A remote can hold a token: never repeat it.
    if report["repository"]:
        report["repository"] = re.sub(r"//[^/@]+@", "//", report["repository"])
    if run(project, "git", "rev-parse", "--show-toplevel") is None:
        report["problem"] = "This folder is not a git repository."
    pubspec = read(project / "pubspec.yaml")
    if re.search(r"^\s+sdk:\s*flutter\s*$", pubspec, flags=re.M) and ((project / "android").is_dir() or (project / "ios").is_dir()):
        config, notes, questions = detect_flutter(project)
        top = run(project, "git", "rev-parse", "--show-toplevel")
        if top and Path(top).resolve() != project.resolve():
            notes.insert(0, f"STOP: the app is in a folder of the repository {top}. The workflows expect it at the root.")
        report.update(kind="flutter", notes=notes, ask=questions, config=config)
    else:
        kind, facts = detect_other(project)
        report.update(kind=kind, facts=facts)
        inner = [str(path.parent.relative_to(project)) for path in sorted(project.glob("*/pubspec.yaml"))]
        if inner:
            report["notes"] = [f"There are Dart or Flutter projects in: {', '.join(inner)}."]
    return report


def platforms(config):
    flavors = config["flavors"].values()
    return any(flavor.get("ios") for flavor in flavors), any(flavor.get("android") for flavor in flavors)


def payload(config, checks_only=False):
    """Every file the project gets, by its path, with its content."""
    ios, android = platforms(config)
    files = {}
    for path in sorted(ASSETS.rglob("*")):
        relative = path.relative_to(ASSETS).as_posix()
        if not path.is_file() or "__pycache__" in path.parts or path.name == ".DS_Store":
            continue
        if (relative.startswith("ios/") and not ios) or (relative.startswith("android/") and not android):
            continue
        if checks_only and PUBLISHING.search(relative):
            continue
        files[relative] = path.read_bytes()
    files[CONFIG] = (json.dumps(config, indent=2, ensure_ascii=False) + "\n").encode()
    return files


def install(project, config, replace=False, dry_run=False, checks_only=False):
    found = project_config.problems(config)
    if found:
        raise Refusal("The configuration is not right:\n  " + "\n  ".join(found))
    top = run(project, "git", "rev-parse", "--show-toplevel")
    if top is None or Path(top).resolve() != project.resolve():
        raise Refusal("The project must be the root of a git repository.")
    android = platforms(config)[1] and not checks_only
    files = payload(config, checks_only)
    try:  # The same values, however the file is laid out, are no change.
        if json.loads(read(project / CONFIG) or "null") == config:
            del files[CONFIG]
    except ValueError:
        pass
    gradle_path = gradle_file(project)
    apply_signing = False
    if android:
        if not gradle_path:
            raise Refusal("android/app has no build.gradle or build.gradle.kts.")
        gradle = read(gradle_path)
        apply_signing = SIGNING not in without_comments(gradle) and not signs_by_key_properties(gradle)
        if signs_by_key_properties(gradle):
            del files[f"android/app/{SIGNING}"]

    changes, differing = [], []
    for relative, content in files.items():
        target = project / relative
        # Never through a link to somewhere else.
        if any(path.is_symlink() for path in (target, *target.parents) if path != project and project in path.parents):
            raise Refusal(f"{relative} goes through a symbolic link.")
        if not target.exists():
            changes.append((relative, "add"))
        elif not target.is_file():
            raise Refusal(f"{relative} is there and is not a file.")
        elif target.read_bytes() != content:
            changes.append((relative, "replace"))
            differing.append(relative)
    if differing and not replace:
        raise Refusal(
            "The project has its own version of these files. Nothing was written:\n  " + "\n  ".join(differing)
            + "\nCompare them first. --replace overwrites them, once git holds them."
        )
    unsaved = [path for path in differing if path not in tracked(project, path) or run(project, "git", "diff", "--quiet", "HEAD", "--", path) is None]
    if unsaved:
        raise Refusal("git could not bring these back, so they were not replaced. Commit them first:\n  " + "\n  ".join(unsaved))

    if apply_signing:
        changes.append((gradle_path.relative_to(project).as_posix(), f"apply {SIGNING}"))
    ignore = []
    if android and run(project, "git", "check-ignore", "-q", "android/key.properties") is None:
        ignore.append("/android/key.properties")
    if run(project, "git", "check-ignore", "-q", "test-output.txt") is None:
        ignore.append("/test-output.txt")
    if ignore:
        changes.append((".gitignore", "ignore " + ", ".join(ignore)))
    for relative, action in changes:
        print(f"{'Would ' if dry_run else ''}{action}: {relative}")
    if not changes:
        print("Everything is there already.")
    if dry_run:
        return

    for relative, content in files.items():
        target = project / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        if target.suffix in (".sh", ".py"):
            target.chmod(0o755)
    if apply_signing:
        line = f'apply(from = "{SIGNING}")' if gradle_path.suffix == ".kts" else f'apply from: "{SIGNING}"'
        text = gradle_path.read_text(encoding="utf-8")
        gradle_path.write_text(
            text.rstrip("\n") + f"\n\n// The upload key, over whatever signs the release above.\n{line}\n", encoding="utf-8"
        )
    if ignore:
        path = project / ".gitignore"
        text = read(path)
        path.write_text(
            text + ("" if not text or text.endswith("\n") else "\n")
            + "\n# The upload key's passwords, and the output of scripts/ci/check.sh\n" + "\n".join(ignore) + "\n",
            encoding="utf-8",
        )


def needs(project):
    """The list for the person, from the project's configuration."""
    try:
        config = json.loads(read(project / CONFIG) or "null")
    except ValueError as error:
        raise Refusal(f"{CONFIG} is not valid JSON: {error}") from error
    if config is None:
        raise Refusal(f"The project has no {CONFIG} yet: run install first.")
    found = project_config.problems(config)
    if found:
        raise Refusal(f"{CONFIG} is not right:\n  " + "\n  ".join(found))
    ios, android = platforms(config)
    parts = (["ios"] if ios else []) + (["android", "play"] if android else []) + (["files"] if config.get("secret_files") else [])

    listed = run(project, "gh", "secret", "list", "--json", "name", "--jq", ".[].name")
    print("1. Keys, set by the person in a terminal (never in a chat):")
    if listed is None:
        print("   gh could not list this repository's secrets, so which are set is not known.")
    waiting = []
    for part in parts:
        missing = [name for name in SECRETS[part] if listed is None or name not in listed.splitlines()]
        print(f"   {part}: " + (", ".join(missing) if missing else "all set"))
        if missing:
            waiting.append(part)
    if waiting:
        print(f"   ./scripts/setup_secrets.sh {' '.join(waiting)}")
    print("   Optional: packages (private GitHub packages), mail (e-mails about the runs).")

    print("2. On the stores' websites (docs/publishing.md, One-time setup):")
    for name, flavor in config["flavors"].items():
        if flavor.get("ios"):
            store = flavor["ios"]
            print(f"   {name}, App Store Connect: the app {store['bundle_id']}, and an internal TestFlight group named "
                  f"{store['testflight_group']} with automatic distribution off.")
        if flavor.get("android"):
            store = flavor["android"]
            print(f"   {name}, Play Console: the app {store['application_id']}, its testers on the track {store['track']}, "
                  "and the service account allowed to release to testing tracks.")

    links = [f"{name}: {key}" for name, flavor in config["flavors"].items()
             for key, empty in (("app_store_id", flavor.get("ios") and not flavor["ios"].get("app_store_id")),
                                ("console_url", flavor.get("android") and not flavor["android"].get("console_url"))) if empty]
    info = read(project / "ios/Runner/Info.plist")
    print("3. Values to tell the agent:")
    if ios and "ITSAppUsesNonExemptEncryption" not in info:
        print("   Whether the app uses non-exempt encryption (ITSAppUsesNonExemptEncryption is not in Info.plist).")
    print("   For links in the e-mails only: " + ("; ".join(links) if links else "nothing") + ".")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("detect", "install", "needs"):
        command = commands.add_parser(name)
        command.add_argument("project", type=Path)
        if name == "detect":
            command.add_argument("--out", type=Path, help="Also write the proposed configuration to this file.")
        if name == "install":
            command.add_argument("--config", type=Path, required=True)
            command.add_argument("--replace", action="store_true", help="Overwrite files of the same name that git holds.")
            command.add_argument("--checks-only", action="store_true", help="Leave the publishing for later.")
            command.add_argument("--dry-run", action="store_true", help="Say what would change and write nothing.")
    args = parser.parse_args()
    project = args.project.expanduser().resolve()
    try:
        if not project.is_dir():
            raise Refusal(f"There is no folder {project}.")
        if args.command == "detect":
            report = detect(project)
            print(json.dumps(report, indent=2, ensure_ascii=False))
            if args.out:
                if "config" not in report:
                    raise Refusal("Only a Flutter app has a proposed configuration.")
                args.out.write_text(json.dumps(report["config"], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        elif args.command == "install":
            install(project, json.loads(args.config.read_text(encoding="utf-8")), args.replace, args.dry_run, args.checks_only)
        else:
            needs(project)
    except (Refusal, OSError, ValueError) as error:
        print(f"Stopped: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
