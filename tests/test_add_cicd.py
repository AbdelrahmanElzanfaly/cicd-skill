import copy
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / 'skills' / 'add-cicd'
ASSETS = SKILL / 'assets' / 'flutter'
sys.dont_write_bytecode = True
sys.path.insert(0, str(SKILL / 'scripts'))
import cicd  # noqa: E402

CONFIG = {
    'app_name': 'My App',
    'flutter_version': '3.50.2',
    'flavors': {
        'dev': {
            'source': 'origin/main',
            'native_flavor': None,
            'build_args': ['--dart-define=FLAVOR=dev'],
            'ios': {'bundle_id': 'com.acme.app', 'app_store_id': None, 'testflight_group': 'Dev'},
            'android': {'application_id': 'com.acme.app', 'track': 'internal', 'console_url': None},
        },
    },
}
GRADLE = '''android {
    defaultConfig {
        applicationId = "com.acme.app"
    }
    buildTypes {
        release {
            // key.properties "storeFile" signingConfigs: only words in a comment
            signingConfig = signingConfigs.getByName("debug")
        }
    }
}
'''
PBXPROJ = '''
\t\tA /* Release */ = {
\t\t\tisa = XCBuildConfiguration;
\t\t\tbuildSettings = {
\t\t\t\tPRODUCT_BUNDLE_IDENTIFIER = com.acme.app;
\t\t\t};
\t\t\tname = Release;
\t\t};
\t\tB /* Release */ = {
\t\t\tisa = XCBuildConfiguration;
\t\t\tbuildSettings = {
\t\t\t\tPRODUCT_BUNDLE_IDENTIFIER = com.acme.app.RunnerTests;
\t\t\t};
\t\t\tname = Release;
\t\t};
'''


def changed(**values):
    config = copy.deepcopy(CONFIG)
    config.update(values)
    return config


class ProjectTests(unittest.TestCase):
    """Against a small Flutter project in a temporary folder."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name).resolve() / 'my app'
        self.write('pubspec.yaml', 'name: my_app\nversion: 1.2.0+3\nenvironment:\n  sdk: ^3.0.0\n  flutter: 3.50.2\ndependencies:\n  flutter:\n    sdk: flutter\n')
        self.write('lib/main.dart', "const flavor = String.fromEnvironment('FLAVOR');\n")
        self.write('test/main_test.dart', 'void main() {}\n')
        self.write('android/app/build.gradle.kts', GRADLE)
        self.write('android/gradle/wrapper/gradle-wrapper.properties', 'distributionUrl=gradle-9.3.1-all.zip\n')
        self.write('ios/Runner.xcodeproj/project.pbxproj', PBXPROJ)
        self.git('init', '-q', '-b', 'main')
        self.commit()

    def write(self, path, text):
        target = self.project / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)

    def git(self, *args):
        subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.com', *args], cwd=self.project, check=True, capture_output=True)

    def commit(self):
        self.git('add', '-A')
        self.git('commit', '-q', '-m', 'State')

    def snapshot(self):
        return {p.relative_to(self.project).as_posix(): p.read_bytes()
                for p in self.project.rglob('*') if p.is_file() and '.git' not in p.relative_to(self.project).parts}

    def install(self, config=CONFIG, **options):
        cicd.install(self.project, copy.deepcopy(config), **options)

    def test_detects_the_project(self):
        report = cicd.detect(self.project)
        config = report['config']
        self.assertEqual(report['kind'], 'flutter')
        self.assertEqual((config['app_name'], config['flutter_version'], config['java_version']), ('My App', '3.50.2', '21'))
        dev = config['flavors']['dev']
        self.assertEqual(dev['build_args'], ['--dart-define=FLAVOR=dev'])
        self.assertEqual(dev['ios']['bundle_id'], 'com.acme.app')
        self.assertEqual(dev['android']['application_id'], 'com.acme.app')
        self.assertEqual(cicd.project_config.problems(config), [])

    def test_finds_a_flavor_read_in_a_package(self):
        self.write('lib/main.dart', 'void main() {}\n')
        self.write('packages/core/pubspec.yaml', 'name: core\n')
        self.write('packages/core/lib/core.dart', "const flavor = String.fromEnvironment('FLAVOR');\n")
        self.commit()
        config = cicd.detect(self.project)['config']
        self.assertEqual(config['flavors']['dev']['build_args'], ['--dart-define=FLAVOR=dev'])
        self.assertEqual(config['packages'], [{'path': 'packages/core', 'analyze_args': '', 'test': False}])

    def test_reads_native_flavors_in_both_gradle_languages(self):
        kotlin = GRADLE.replace('buildTypes', '''productFlavors {
        create("dev") { applicationIdSuffix = ".dev" }
        create("prod") { dimension = "default" }
    }
    buildTypes''')
        groovy = '''android {
    defaultConfig { applicationId "com.acme.app" }
    productFlavors {
        dev { applicationIdSuffix ".dev" }
        prod { dimension "default" }
    }
}'''
        for gradle in (kotlin, groovy):
            self.assertEqual(cicd.android_flavors(gradle), {'dev': 'com.acme.app.dev', 'prod': 'com.acme.app'})

    def test_names_ignored_files_a_build_needs_but_never_a_key(self):
        self.write('.gitignore', '.env\n*.jks\nandroid/key.properties\n')
        for path in ('.env', 'android/key.properties', 'android/app/upload.jks'):
            self.write(path, 'x')
        self.assertEqual(cicd.detect(self.project)['config']['secret_files'], ['.env'])

    def test_a_token_in_the_remote_is_not_repeated(self):
        self.git('remote', 'add', 'origin', 'https://someone:a-token@github.com/acme/app.git')
        self.assertNotIn('a-token', json.dumps(cicd.detect(self.project)))

    def test_a_node_project_is_described(self):
        shutil.rmtree(self.project / 'lib')
        (self.project / 'pubspec.yaml').unlink()
        self.write('package.json', '{"scripts": {"test": "jest"}}')
        self.write('package-lock.json', '{}')
        report = cicd.detect(self.project)
        self.assertEqual((report['kind'], report['facts']['package_managers']), ('node', ['npm']))
        self.assertNotIn('config', report)

    def test_installs_once(self):
        self.install()
        first = self.snapshot()
        self.assertIn('.github/workflows/publish.yml', first)
        self.assertIn('/android/key.properties', first['.gitignore'].decode())
        self.assertEqual(first['android/app/build.gradle.kts'].decode().count('apply(from = "release-signing.gradle")'), 1)
        self.assertTrue((self.project / 'scripts/publish.sh').stat().st_mode & 0o100)
        self.install()
        self.assertEqual(self.snapshot(), first)

    def test_updates_from_the_projects_own_configuration(self):
        self.install()
        path = self.project / '.github/cicd.json'
        path.write_text(json.dumps(CONFIG))
        (self.project / 'scripts/publish.sh').unlink()
        self.install(json.loads(path.read_text()))
        self.assertEqual(path.read_text(), json.dumps(CONFIG))
        self.assertTrue((self.project / 'scripts/publish.sh').is_file())

    def test_a_dry_run_writes_nothing(self):
        before = self.snapshot()
        self.install(dry_run=True)
        self.assertEqual(self.snapshot(), before)

    def test_keeps_the_projects_own_files(self):
        self.write('ios/fastlane/Fastfile', 'mine')
        before = self.snapshot()
        with self.assertRaisesRegex(cicd.Refusal, 'ios/fastlane/Fastfile'):
            self.install()
        # Not even on request while git does not hold it.
        with self.assertRaisesRegex(cicd.Refusal, 'Commit them first'):
            self.install(replace=True)
        self.assertEqual(self.snapshot(), before)
        self.commit()
        self.install(replace=True)
        self.assertNotEqual((self.project / 'ios/fastlane/Fastfile').read_text(), 'mine')

    def test_keeps_a_release_signed_from_key_properties(self):
        signed = '''val keys = rootProject.file("key.properties")
android { signingConfigs { create("release") {
    storeFile = file(keys["storeFile"]); storePassword = keys["storePassword"]
    keyAlias = keys["keyAlias"]; keyPassword = keys["keyPassword"]
} } }
'''
        self.write('android/app/build.gradle.kts', signed)
        self.install()
        self.assertEqual((self.project / 'android/app/build.gradle.kts').read_text(), signed)
        self.assertFalse((self.project / 'android/app/release-signing.gradle').exists())

    def test_one_platform_alone(self):
        config = copy.deepcopy(CONFIG)
        config['flavors']['dev']['android'] = None
        self.install(config)
        self.assertFalse((self.project / 'android/fastlane').exists())
        self.assertNotIn('release-signing', (self.project / 'android/app/build.gradle.kts').read_text())

    def test_checks_alone_then_the_publishing(self):
        self.install(checks_only=True)
        files = self.snapshot()
        self.assertIn('.github/workflows/checks.yml', files)
        self.assertEqual([path for path in files if 'publish' in path or 'fastlane' in path or 'Gemfile' in path], [])
        self.assertEqual(files['android/app/build.gradle.kts'].decode(), GRADLE)
        self.install()
        self.assertIn('.github/workflows/publish.yml', self.snapshot())

    def test_the_files_in_a_secret_survive_packing(self):
        self.install(changed(secret_files=['.env', 'config/a b.json']))
        out = subprocess.run([sys.executable, 'scripts/ci/config.py', 'secret-files'], cwd=self.project, check=True, capture_output=True, text=True)
        self.assertEqual(out.stdout.splitlines(), ['.env', 'config/a b.json'])


class ConfigTests(unittest.TestCase):
    config = cicd.project_config

    def test_refuses_what_would_fail_or_reach_the_public(self):
        public = copy.deepcopy(CONFIG)
        public['flavors']['dev']['android']['track'] = 'production'
        for config, word in (
            (public, 'testers only'),
            (changed(secret_files=['../other/.env']), 'inside the project'),
            (changed(secret_files=['/etc/passwd']), 'inside the project'),
            (changed(flutter_version='stable'), 'full version'),
            (changed(flavors={}), 'name one'),
            (changed(flavours={}), "Unknown key 'flavours'"),
        ):
            self.assertIn(word, ' '.join(self.config.problems(config)))
        self.assertEqual(self.config.problems(CONFIG), [])

    def test_outputs_of_a_native_flavor(self):
        config = copy.deepcopy(CONFIG)
        config['flavors']['dev']['native_flavor'] = 'dev'
        self.assertEqual(self.config.outputs(config, 'dev')['aab'], 'build/app/outputs/bundle/devRelease/app-dev-release.aab')


class TemplateTests(unittest.TestCase):
    def text(self, path):
        return (ASSETS / path).read_text(encoding='utf-8')

    def test_every_secret_is_set_by_the_script_and_in_the_docs(self):
        used = set()
        for path in ('checks.yml', 'publish.yml'):
            used |= set(re.findall(r'secrets\.([A-Z0-9_]+)', self.text(f'.github/workflows/{path}')))
        script = set(re.findall(r'\bsecret ([A-Z0-9_]+)', self.text('scripts/setup_secrets.sh')))
        docs = self.text('docs/publishing.md')
        self.assertEqual(used, script)
        self.assertEqual({name for name in used if f'`{name}`' not in docs}, set())
        self.assertLessEqual({name for names in cicd.SECRETS.values() for name in names}, used)

    def test_the_skill_holds_no_machine_or_person(self):
        """The repository is public, and the files are copied into every project."""
        for path in SKILL.rglob('*'):
            if path.is_file():
                text = path.read_text(encoding='utf-8')
                self.assertNotRegex(text, r'/Users/|/home/[a-z]|C:\\Users', path)
                addresses = set(re.findall(r'[\w.+-]+@[\w-]+\.[\w.]+', text)) - {'git@github.com'}
                self.assertEqual({a for a in addresses if not a.endswith(('example.com', 'github.com'))}, set(), path)

    def test_jobs_after_a_skippable_one_say_when_they_run(self):
        jobs = re.split(r'^  (?=[a-z-]+:\n    name:)', self.text('.github/workflows/publish.yml').split('\njobs:\n')[1], flags=re.M)
        for job in jobs:
            needs = re.search(r'^    needs: (.+)$', job, flags=re.M)
            if needs and needs.group(1) not in ('setup',):
                self.assertIn('!cancelled()', job, job.split(':')[0])

    def test_readme_example_is_a_valid_configuration(self):
        readme = (ROOT / 'README.md').read_text(encoding='utf-8')
        example = json.loads(re.search(r'```json\n(.*?)```', readme, re.S).group(1))
        self.assertEqual(cicd.project_config.problems(example), [])

    def test_codex_finds_it_by_name(self):
        meta = (SKILL / 'agents' / 'openai.yaml').read_text(encoding='utf-8')
        self.assertIn('$add-cicd', meta)
        short = re.search(r'short_description: "([^"]+)"', meta).group(1)
        self.assertTrue(25 <= len(short) <= 64, short)

    @unittest.skipUnless(shutil.which('actionlint'), 'actionlint is not installed')
    def test_workflows_pass_actionlint(self):
        with tempfile.TemporaryDirectory() as temp:
            shutil.copytree(ASSETS, temp, dirs_exist_ok=True)
            subprocess.run(['git', 'init', '-q'], cwd=temp, check=True)
            example = re.search(r'```yaml\n(name: Checks.*?)```', (SKILL / 'references/other-stacks.md').read_text(), flags=re.S)
            (Path(temp) / '.github/workflows/node.yml').write_text(example.group(1))
            result = subprocess.run(['actionlint'], cwd=temp, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout)

    @unittest.skipUnless(shutil.which('shellcheck'), 'shellcheck is not installed')
    def test_scripts_pass_shellcheck(self):
        scripts = [str(path) for path in ASSETS.rglob('*.sh')]
        result = subprocess.run(['shellcheck', '-S', 'warning', *scripts], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout)


if __name__ == '__main__':
    unittest.main()
