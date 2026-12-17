#!/usr/bin/env python3
"""Install the add-cicd skill for Claude Code or Codex without overwriting local edits silently."""
import argparse
import os
from pathlib import Path
import shutil
import sys
import tempfile

NAMES = ('add-cicd',)
SOURCE = Path(__file__).resolve().parent / 'skills'
# Where each tool looks for skills, under the home folder or a project.
TOOL_DIRS = {'claude': ('.claude', 'skills'), 'codex': ('.agents', 'skills')}


def files_in(directory):
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError(f'Expected a real directory: {directory}')
    result = {}
    for path in directory.rglob('*'):
        if path.is_symlink():
            raise ValueError(f'Symlinks are not supported: {path}')
        if path.is_file():
            result[path.relative_to(directory).as_posix()] = path.read_bytes()
    return result


def install(destination, replace=False, dry_run=False):
    destination = Path(destination).expanduser().absolute()
    for path in (destination, *destination.parents):
        if path.is_symlink():
            raise ValueError(f'Refusing a symlinked destination: {path}')
    plans = []
    for name in NAMES:
        source = SOURCE / name
        expected = files_in(source)
        if not expected.get('SKILL.md'):
            raise ValueError(f'Missing SKILL.md: {source}')
        target = destination / name
        if target.is_symlink():
            raise ValueError(f'Refusing a symlinked skill: {target}')
        if target.exists():
            actual = files_in(target)
            if actual == expected:
                plans.append((name, 'unchanged'))
            elif replace:
                plans.append((name, 'replace'))
            else:
                raise ValueError(f'Existing skill differs: {target}. Review it first; use --replace to back it up and update.')
        else:
            plans.append((name, 'install'))
    if dry_run:
        for name, action in plans:
            print(f'Would {action}: {destination / name}')
        return
    if all(action == 'unchanged' for _, action in plans):
        print('The installed skill already matches this checkout.')
        return
    destination.mkdir(parents=True, exist_ok=True)
    # Stage on the destination filesystem so final renames remain local.
    with tempfile.TemporaryDirectory(prefix='.cicd-skill-install-', dir=destination.parent) as temp:
        stage = Path(temp)
        for name, action in plans:
            if action != 'unchanged':
                shutil.copytree(SOURCE / name, stage / name)
        backup_root = None
        for name, action in plans:
            target = destination / name
            if action == 'unchanged':
                print(f'Unchanged: {target}')
                continue
            backup = None
            if action == 'replace':
                if backup_root is None:
                    backups = destination.parent / 'skills-backups'
                    if backups.is_symlink():
                        raise ValueError(f'Refusing a symlinked backup directory: {backups}')
                    backups.mkdir(exist_ok=True)
                    backup_root = Path(tempfile.mkdtemp(prefix='cicd-skill-', dir=backups))
                backup = backup_root / name
                os.replace(target, backup)
            try:
                os.replace(stage / name, target)
            except OSError:
                if backup is not None:
                    os.replace(backup, target)
                raise
            print(f'Installed: {target}')
            if backup is not None:
                print(f'Previous version backed up: {backup}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument('--user', action='store_true', help='Install for this machine (~/.claude/skills, or ~/.agents/skills with --tool codex).')
    scope.add_argument('--project', type=Path, help='Install in an existing project (.claude/skills, or .agents/skills with --tool codex).')
    parser.add_argument('--tool', choices=sorted(TOOL_DIRS), default='claude', help='The agent that will load the skills (default: claude).')
    parser.add_argument('--replace', action='store_true', help='Back up a differing installed copy before replacing it.')
    parser.add_argument('--dry-run', action='store_true', help='Print the plan without writing files.')
    args = parser.parse_args()
    try:
        if args.user:
            destination = Path.home().joinpath(*TOOL_DIRS[args.tool])
        else:
            project = args.project.expanduser().absolute()
            if not project.is_dir():
                raise ValueError(f'Project directory does not exist: {project}')
            destination = project.joinpath(*TOOL_DIRS[args.tool])
        install(destination, args.replace, args.dry_run)
    except (OSError, ValueError) as error:
        print(f'Installation failed: {error}', file=sys.stderr)
        return 1
    agent = 'Codex' if args.tool == 'codex' else 'Claude Code'
    print(f'Open a new {agent} session in the target application repository.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
