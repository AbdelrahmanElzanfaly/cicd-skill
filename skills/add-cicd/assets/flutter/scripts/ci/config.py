#!/usr/bin/env python3
"""Reads .github/cicd.json, the one file that says what this project publishes.

    config.py check                   says what is wrong with the file, if anything
    config.py outputs [<flavor>]      key=value lines for GITHUB_OUTPUT
    config.py source <flavor>         the ref the flavor is published from
    config.py build-args <flavor>     extra arguments of flutter build, one a line
    config.py prepare                 commands to run after flutter pub get, one a line
    config.py secret-files            files git does not hold and the build needs, one a line
    config.py packages                path, analyze arguments and whether to test,
                                      separated by |, one package a line

Nothing in the file is secret: keys and passwords are GitHub secrets
(docs/publishing.md).
"""

import json
import re
import sys
from pathlib import Path

FILE = ".github/cicd.json"
# Testers only. This pipeline never releases to the public.
TRACKS = ("internal", "alpha", "beta")
NAME = re.compile(r"[a-z][a-z0-9-]*")
VERSION = re.compile(r"\d+\.\d+\.\d+([-+.][0-9A-Za-z.-]+)?")
IDENTIFIER = re.compile(r"[A-Za-z][A-Za-z0-9_-]*(\.[A-Za-z0-9_-]+)+")
TOP_KEYS = {
    "app_name", "flutter_version", "java_version", "analyze_args", "prepare",
    "packages", "secret_files", "obfuscate", "audit", "flavors",
}
FLAVOR_KEYS = {"source", "native_flavor", "build_args", "ios", "android"}


def is_text(value):
    return isinstance(value, str) and bool(value.strip()) and "\n" not in value


def is_inside(value):
    """Whether value is a path that stays in the project."""
    return is_text(value) and not Path(value).is_absolute() and ".." not in Path(value).parts


def problems(config):
    """What is wrong with the file, as sentences; nothing when it is right."""
    found = []

    def need(condition, message):
        if not condition:
            found.append(message)
        return bool(condition)

    if not need(isinstance(config, dict), "The file is not a JSON object."):
        return found
    for key in sorted(set(config) - TOP_KEYS):
        found.append(f"Unknown key '{key}'.")
    need(is_text(config.get("app_name")), "app_name: the app's name is missing.")
    need(VERSION.fullmatch(str(config.get("flutter_version", ""))), "flutter_version: give a full version, such as 3.50.2.")
    need(str(config.get("java_version", "21")).isdigit(), "java_version: give a major version, such as 21.")
    need(isinstance(config.get("analyze_args", ""), str), "analyze_args: give text.")
    need(isinstance(config.get("obfuscate", False), bool), "obfuscate: give true or false.")
    prepare = config.get("prepare", [])
    need(isinstance(prepare, list) and all(is_text(line) for line in prepare), "prepare: give a list of commands.")
    files = config.get("secret_files", [])
    need(isinstance(files, list) and all(is_inside(path) for path in files), "secret_files: give a list of paths inside the project.")

    packages = config.get("packages", [])
    if need(isinstance(packages, list), "packages: give a list."):
        for package in packages:
            need(
                isinstance(package, dict) and is_inside(package.get("path")) and "|" not in package["path"]
                and isinstance(package.get("analyze_args", ""), str) and "|" not in package.get("analyze_args", "")
                and isinstance(package.get("test", True), bool),
                f"packages: {package!r} needs a path, and may have analyze_args (text) and test (true or false).",
            )

    audit = config.get("audit")
    if audit is not None:
        need(
            isinstance(audit, dict) and VERSION.fullmatch(str(audit.get("aegis_version", ""))) and is_text(audit.get("profile")),
            "audit: give aegis_version and profile, or null.",
        )

    flavors = config.get("flavors")
    if not need(isinstance(flavors, dict) and flavors, "flavors: name one at least."):
        return found
    for name, flavor in flavors.items():
        where = f"flavors.{name}"
        need(NAME.fullmatch(name), f"{where}: use small letters, digits and hyphens.")
        if not need(isinstance(flavor, dict), f"{where}: give an object."):
            continue
        for key in sorted(set(flavor) - FLAVOR_KEYS):
            found.append(f"{where}: unknown key '{key}'.")
        need(is_text(flavor.get("source")), f"{where}.source: the branch it is published from is missing, such as origin/main.")
        native = flavor.get("native_flavor")
        need(native is None or re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", str(native)), f"{where}.native_flavor: give its name, or null.")
        args = flavor.get("build_args", [])
        need(isinstance(args, list) and all(is_text(arg) for arg in args), f"{where}.build_args: give a list of arguments.")
        ios, android = flavor.get("ios"), flavor.get("android")
        need(ios or android, f"{where}: give ios, android or both.")
        if ios:
            need(IDENTIFIER.fullmatch(str(ios.get("bundle_id", ""))), f"{where}.ios.bundle_id is missing.")
            need(is_text(ios.get("testflight_group")), f"{where}.ios.testflight_group is missing.")
            store = ios.get("app_store_id")
            need(store is None or str(store).isdigit(), f"{where}.ios.app_store_id: give the app's number on App Store Connect, or null.")
        if android:
            need(IDENTIFIER.fullmatch(str(android.get("application_id", ""))), f"{where}.android.application_id is missing.")
            need(android.get("track") in TRACKS, f"{where}.android.track: one of {', '.join(TRACKS)} (testers only).")
            url = android.get("console_url")
            need(
                url is None or str(url).startswith("https://play.google.com/console/"),
                f"{where}.android.console_url: give the app's address in Play Console, or null.",
            )
    return found


def stop(message):
    print(f"::error::{message}", file=sys.stderr)
    sys.exit(1)


def load(root="."):
    path = Path(root) / FILE
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        stop(f"{FILE} is not here.")
    except ValueError as error:
        stop(f"{FILE} is not valid JSON: {error}")
    found = problems(config)
    if found:
        for problem in found:
            print(f"::error::{FILE}: {problem}", file=sys.stderr)
        sys.exit(1)
    return config


def flavor_of(config, name):
    if name not in config["flavors"]:
        stop(f"No flavor '{name}' in {FILE}. It has: {', '.join(config['flavors'])}.")
    return config["flavors"][name]


def outputs(config, name=None):
    audit = config.get("audit") or {}
    values = {
        "app_name": config["app_name"],
        "flutter_version": config["flutter_version"],
        "java_version": config.get("java_version", "21"),
        "audit": "true" if audit else "false",
    }
    if name is None:
        return values
    flavor = flavor_of(config, name)
    ios, android = flavor.get("ios") or {}, flavor.get("android") or {}
    native = flavor.get("native_flavor")
    bundle = "build/app/outputs/bundle"
    if len(config["flavors"]) > 1:
        values["app_name"] += f" ({name.capitalize()})"
    values.update({
        "flavor": name,
        "ios": "true" if ios else "false",
        "android": "true" if android else "false",
        "ios_id": ios.get("bundle_id", ""),
        "android_id": android.get("application_id", ""),
        "testflight_group": ios.get("testflight_group", ""),
        "testflight_url": (
            f"https://appstoreconnect.apple.com/apps/{ios['app_store_id']}/testflight/ios"
            if ios.get("app_store_id") else "https://appstoreconnect.apple.com/apps"
        ),
        "play_track": android.get("track", ""),
        "play_url": android.get("console_url") or "https://play.google.com/console",
        # Gradle writes the first letter after the flavor in capitals.
        "aab": (
            f"{bundle}/{native}Release/app-{native}-release.aab"
            if native else f"{bundle}/release/app-release.aab"
        ),
    })
    return values


def main():
    args = sys.argv[1:]
    command, rest = (args[0], args[1:]) if args else ("", [])
    if command in ("source", "build-args") and len(rest) != 1:
        stop(f"config.py {command} needs a flavor.")
    if command == "check":
        load()
        print(f"{FILE} is right.")
    elif command == "outputs":
        for key, value in outputs(load(), rest[0] if rest else None).items():
            print(f"{key}={value}")
    elif command == "source":
        print(flavor_of(load(), rest[0])["source"])
    elif command == "build-args":
        config = load()
        flavor = flavor_of(config, rest[0])
        native = flavor.get("native_flavor")
        lines = ["--flavor", native] if native else []
        print("\n".join(lines + flavor.get("build_args", [])))
    elif command == "prepare":
        print("\n".join(load().get("prepare", [])))
    elif command == "secret-files":
        print("\n".join(load().get("secret_files", [])))
    elif command == "packages":
        for package in load().get("packages", []):
            test = "true" if package.get("test", True) else "false"
            print(f"{package['path']}|{package.get('analyze_args', '')}|{test}")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
