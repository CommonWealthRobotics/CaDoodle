import hashlib
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
PREPARE = ROOT / '.github/scripts/prepare-release-artifacts.sh'
DEBIAN = ROOT / '.github/scripts/add-debian-launcher.sh'
COPIES = {
    'CaDoodle-Linux-arm64.AppImage': 'linux-aarch64.AppImage',
    'CaDoodle-Linux-arm64.deb': 'linux-aarch64.deb',
    'CaDoodle-Linux-x86_64.AppImage': 'linux-x86_64.AppImage',
    'CaDoodle-Linux-x86_64.deb': 'linux-x86_64.deb',
    'CaDoodle-MacOS-arm64.dmg': 'macos-arm64.dmg',
    'CaDoodle-MacOS-x86_64.dmg': 'macos-x86_64.dmg',
    'CaDoodle-Windows-x86_64.zip': 'windows-x64-portable.zip',
}
ORIGINALS = [*COPIES, 'CaDoodle-Windows-System-x86_64.exe',
             'CaDoodle-Windows-x86_64.exe', 'CaDoodle-Linux-arm64-bookworm.AppImage',
             'CaDoodle-Linux-arm64-bookworm.deb']


def run(script, *args, cwd):
    return subprocess.run(['bash', str(script), *map(str, args)], cwd=cwd,
                          capture_output=True, text=True)


class ReleaseArtifactsTests(unittest.TestCase):
    def test_originals_and_copies_are_all_checksummed(self):
        for tag, version in [('1.9.17', '1.9.17'), ('1.9.015', '1.9.15'),
                             ('v01.009.00015', '1.9.15'), ('000.000.000', '0.0.0')]:
            with self.subTest(tag=tag), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                contents = {name: name.encode() + b'\x00\xffpayload' for name in ORIGINALS}
                for name, data in contents.items():
                    (root / name).write_bytes(data)
                (root / 'CaDoodle-ApplicationInstall.zip').write_bytes(b'not a release asset')
                result = run(PREPARE, tag, cwd=root)
                self.assertEqual(result.returncode, 0, result.stderr)
                for name, data in contents.items():
                    self.assertEqual((root / name).read_bytes(), data)
                for name, suffix in COPIES.items():
                    target = f'cadoodle-{version}-{suffix}'
                    self.assertEqual((root / target).read_bytes(), contents[name])
                sums = {}
                for line in (root / 'SHA256SUMS.txt').read_text().splitlines():
                    digest, name = line.split('  ', 1)
                    self.assertNotIn(name, sums)
                    sums[name] = digest
                    self.assertEqual(digest, hashlib.sha256((root / name).read_bytes()).hexdigest())
                self.assertEqual(set(sums), set(ORIGINALS) | {
                    f'cadoodle-{version}-{suffix}' for suffix in COPIES.values()})
                checked = subprocess.run(['sha256sum', '--check', 'SHA256SUMS.txt'],
                                         cwd=root, capture_output=True)
                self.assertEqual(checked.returncode, 0)
                (root / 'CaDoodle-Windows-x86_64.zip').write_bytes(b'changed')
                checked = subprocess.run(['sha256sum', '--check', 'SHA256SUMS.txt'],
                                         cwd=root, capture_output=True)
                self.assertNotEqual(checked.returncode, 0)

    def test_missing_original_prevents_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ORIGINALS[:-1]:
                (root / name).write_bytes(b'asset')
            result = run(PREPARE, '1.9.17', cwd=root)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((root / 'SHA256SUMS.txt').exists())

    def test_invalid_tag_cannot_create_artifacts(self):
        for tag in ['', '../1.9.17', '1.9', '1.9.17;touch injected']:
            with self.subTest(tag=tag), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                result = run(PREPARE, tag, cwd=root)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(list(root.iterdir()), [])


class DebianLauncherTests(unittest.TestCase):
    def test_lowercase_command_survives_package_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            stage = root / 'stage'
            binary = stage / 'opt/cadoodle/bin/CaDoodle'
            binary.parent.mkdir(parents=True)
            binary.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
            binary.chmod(0o755)
            control = stage / 'DEBIAN/control'
            control.parent.mkdir()
            control.write_text('Package: cadoodle\nVersion: 1.9.17\nArchitecture: all\n'
                               'Maintainer: Test <test@example.invalid>\nDescription: Test fixture\n')
            result = run(DEBIAN, stage, cwd=root)
            self.assertEqual(result.returncode, 0, result.stderr)
            package = root / 'cadoodle.deb'
            subprocess.run(['dpkg-deb', '--build', '--root-owner-group', str(stage), str(package)],
                           check=True, capture_output=True)
            unpacked = root / 'unpacked'
            subprocess.run(['dpkg-deb', '--extract', str(package), str(unpacked)], check=True)
            command = unpacked / 'usr/bin/cadoodle'
            self.assertTrue(command.is_symlink())
            self.assertEqual(command.resolve(), unpacked / 'opt/cadoodle/bin/CaDoodle')
            result = subprocess.run([str(command), 'argument with spaces'],
                                    capture_output=True, text=True, check=True)
            self.assertEqual(result.stdout, 'argument with spaces\n')

    def test_missing_binary_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            result = run(DEBIAN, directory, cwd=directory)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((Path(directory) / 'usr/bin/cadoodle').exists())


if __name__ == '__main__':
    unittest.main()
