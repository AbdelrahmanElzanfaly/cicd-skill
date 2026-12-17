import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('installer', ROOT / 'install.py')
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.destination = self.root / 'project' / '.claude' / 'skills'

    def test_install_and_idempotent_rerun(self):
        installer.install(self.destination)
        initial = {p: p.stat().st_mtime_ns for p in self.destination.rglob('SKILL.md')}
        installer.install(self.destination)
        self.assertEqual(initial, {p: p.stat().st_mtime_ns for p in self.destination.rglob('SKILL.md')})
        for name in installer.NAMES:
            self.assertEqual(installer.files_in(self.destination / name), installer.files_in(installer.SOURCE / name))

    def test_collision_preflight_preserves_every_existing_file(self):
        target = self.destination / 'add-cicd'
        target.mkdir(parents=True)
        (target / 'SKILL.md').write_text('My custom instructions')
        with self.assertRaises(ValueError):
            installer.install(self.destination)
        self.assertEqual((target / 'SKILL.md').read_text(), 'My custom instructions')
        self.assertEqual(installer.files_in(target), {'SKILL.md': b'My custom instructions'})

    def test_replacement_backs_up_custom_content(self):
        installer.install(self.destination)
        custom = self.destination / 'add-cicd' / 'notes.txt'
        custom.write_text('Keep these notes')
        installer.install(self.destination, replace=True)
        backup = list((self.destination.parent / 'skills-backups').rglob('notes.txt'))
        self.assertEqual(len(backup), 1)
        self.assertEqual(backup[0].read_text(), 'Keep these notes')
        self.assertFalse(custom.exists())

    def test_dry_run_does_not_create_destination(self):
        installer.install(self.destination, dry_run=True)
        self.assertFalse(self.destination.parent.exists())

    def test_symlink_skill_is_rejected(self):
        self.destination.mkdir(parents=True)
        external = self.root / 'external'
        external.mkdir()
        try:
            (self.destination / 'add-cicd').symlink_to(external, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest('Creating symlinks is unavailable on this platform')
        with self.assertRaises(ValueError):
            installer.install(self.destination, replace=True)
        self.assertEqual(list(external.iterdir()), [])

    def test_cli_accepts_project_paths_with_spaces(self):
        project = self.root / 'Project with spaces'
        project.mkdir()
        subprocess.run([sys.executable, str(ROOT / 'install.py'), '--project', str(project)], check=True, capture_output=True)
        self.assertTrue((project / '.claude/skills/add-cicd/SKILL.md').is_file())

    def test_missing_project_is_not_created(self):
        project = self.root / 'missing'
        result = subprocess.run([sys.executable, str(ROOT / 'install.py'), '--project', str(project)], capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(project.exists())

    def test_user_scope_uses_home_without_touching_projects(self):
        isolated_home = self.root / 'isolated-home'
        with patch.object(installer.Path, 'home', return_value=isolated_home):
            with patch.object(sys, 'argv', ['install.py', '--user']):
                self.assertEqual(installer.main(), 0)
        for name in installer.NAMES:
            self.assertTrue((isolated_home / '.claude' / 'skills' / name / 'SKILL.md').is_file())
        self.assertFalse(self.destination.exists())

    def test_codex_user_scope_uses_agents_skills(self):
        isolated_home = self.root / 'isolated-home'
        with patch.object(installer.Path, 'home', return_value=isolated_home):
            with patch.object(sys, 'argv', ['install.py', '--user', '--tool', 'codex']):
                self.assertEqual(installer.main(), 0)
        for name in installer.NAMES:
            self.assertTrue((isolated_home / '.agents' / 'skills' / name / 'SKILL.md').is_file())
        self.assertFalse((isolated_home / '.claude').exists())

    def test_codex_project_scope_uses_agents_skills(self):
        project = self.root / 'codex project'
        project.mkdir()
        subprocess.run([sys.executable, str(ROOT / 'install.py'), '--project', str(project), '--tool', 'codex'], check=True, capture_output=True)
        self.assertTrue((project / '.agents/skills/add-cicd/agents/openai.yaml').is_file())
        self.assertFalse((project / '.claude').exists())


    def test_archives_include_exact_skill_payloads(self):
        output = self.root / 'archives'
        subprocess.run([sys.executable, str(ROOT / 'package_skills.py'), '--output', str(output)], check=True, capture_output=True)
        for name in installer.NAMES:
            with ZipFile(output / f'{name}.zip') as archive:
                expected = {f'{name}/{path}': data for path, data in installer.files_in(installer.SOURCE / name).items()}
                self.assertEqual(set(archive.namelist()), set(expected))
                for path, data in expected.items():
                    self.assertEqual(archive.read(path), data)


class SkillContentTests(unittest.TestCase):
    def test_the_skill_has_name_and_description(self):
        for name in installer.NAMES:
            text = (installer.SOURCE / name / 'SKILL.md').read_text(encoding='utf-8')
            self.assertTrue(text.startswith('---\n'), name)
            front = text.split('---\n', 2)[1]
            fields = dict(line.split(': ', 1) for line in front.strip().splitlines())
            self.assertEqual(fields.get('name'), name)
            self.assertTrue(0 < len(fields.get('description', '')) <= 1024, name)


if __name__ == '__main__':
    unittest.main()
