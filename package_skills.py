#!/usr/bin/env python3
"""Build a portable ZIP of the skill for download or manual upload."""
import argparse
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from install import SOURCE, NAMES, files_in


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path(__file__).resolve().parent / 'dist')
    args = parser.parse_args()
    payloads = {name: files_in(SOURCE / name) for name in NAMES}
    for name, files in payloads.items():
        if not files.get('SKILL.md'):
            raise ValueError(f'Missing SKILL.md for {name}')
    args.output.mkdir(parents=True, exist_ok=True)
    for name, files in payloads.items():
        archive = args.output / f'{name}.zip'
        with ZipFile(archive, 'w', compression=ZIP_DEFLATED) as output:
            for relative, content in sorted(files.items()):
                output.writestr(f'{name}/{relative}', content)
        print(archive)


if __name__ == '__main__':
    main()
