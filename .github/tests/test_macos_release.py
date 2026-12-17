"""Contract tests; fake only macOS tools, not plist parsing or shell cleanup."""
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/verify-macos-release.sh"
FAKE = r'''
import json, os, pathlib, plistlib, shutil, sys
name = pathlib.Path(sys.argv[0]).name
args = sys.argv[1:]
with open(os.environ["CALLS"], "a") as log:
    log.write(json.dumps([name] + args) + "\n")
if name == "hdiutil":
    if args[0] == "attach":
        mount = pathlib.Path(args[args.index("-mountpoint") + 1])
        if os.environ.get("FAIL") == "attach":
            sys.exit(1)
        contents = mount / "CaDoodle.app/Contents"
        contents.mkdir(parents=True)
        info = {"CFBundleIdentifier": os.environ.get("BUNDLE", "com.commonwealthrobotics.cadoodle"),
                "CFBundleShortVersionString": os.environ.get("VERSION", "1.9.16")}
        (contents / "Info.plist").write_bytes(plistlib.dumps(info))
    else:
        if os.environ.get("FAIL") == "detach":
            sys.exit(1)
        app = pathlib.Path(args[1]) / "CaDoodle.app"
        if app.exists():
            shutil.rmtree(app)
        sys.exit(0)
elif name == "codesign":
    check = "notarization" if "--check-notarization" in args else "identity" if "-R" in args else "signature"
    sys.exit(int(os.environ.get("FAIL") == check))
elif name == "spctl":
    if args == ["--status"]:
        print(os.environ.get("STATUS", "assessments enabled"),
              file=sys.stderr if os.environ.get("STATUS_STDERR") else sys.stdout)
        if os.environ.get("STATUS_EXTRA"):
            print("unexpected", file=sys.stderr)
        sys.exit(int(os.environ.get("STATUS_CODE", "0")))
    if os.environ.get("FAIL") == "assessment":
        sys.exit(1)
    policy = {"assessment:verdict": True,
              "assessment:authority": {"assessment:authority:source": "Notarized Developer ID"}}
    mode = os.environ.get("POLICY", "accepted")
    if mode == "malformed":
        print("not a plist")
        sys.exit(0)
    if mode == "negative": policy["assessment:verdict"] = False
    if mode == "string-verdict": policy["assessment:verdict"] = "true"
    if mode == "override": policy["assessment:override"] = True
    if mode == "authority-override": policy["assessment:authority"]["assessment:authority:override"] = True
    if mode == "malformed-override": policy["assessment:override"] = "false"
    if mode == "no-source": policy["assessment:authority"] = {}
    sys.stdout.buffer.write(plistlib.dumps(policy))
'''


class MacReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="mac release tests ")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        for tool in ("hdiutil", "codesign", "spctl"):
            path = self.bin / tool
            path.write_text(f"#!{sys.executable}\n" + FAKE)
            path.chmod(0o755)
        self.dmg = self.root / "CaDoodle release.dmg"
        self.dmg.touch()
        self.log = self.root / "calls.jsonl"

    def run_verifier(self, **env):
        result = subprocess.run(
            ["bash", str(SCRIPT), str(self.dmg), "1.9.16"],
            env={**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}",
                 "TMPDIR": str(self.root), "CALLS": str(self.log), **env},
            capture_output=True, text=True,
        )
        self.calls = [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []
        return result

    def assert_cleaned(self):
        attach = self.calls[0]
        mount = attach[attach.index("-mountpoint") + 1]
        self.assertEqual(self.calls[-1], ["hdiutil", "detach", mount])
        self.assertFalse(Path(mount).exists())

    def test_happy_path_and_exact_commands(self):
        result = self.run_verifier()
        self.assertEqual(result.returncode, 0, result.stderr)
        attach = self.calls[0]
        self.assertIn("-readonly", attach)
        self.assertIn(str(self.dmg), attach)
        app = str(Path(attach[attach.index("-mountpoint") + 1]) / "CaDoodle.app")
        self.assertEqual(self.calls[1], ["codesign", "--verify", "--all-architectures", "--deep", "--strict", app])
        requirement = ('=anchor apple generic and certificate 1[field.1.2.840.113635.100.6.2.6] exists '
                       'and certificate leaf[field.1.2.840.113635.100.6.1.13] exists '
                       'and certificate leaf[subject.OU]="HWP9CM2X42" '
                       'and (identifier "com.commonwealthrobotics.cadoodle")')
        self.assertEqual(self.calls[2], ["codesign", "--verify", "--all-architectures", "--strict", "-R", requirement, app])
        self.assertEqual(self.calls[3], ["codesign", "--verify", "--check-notarization", "-R=notarized", app])
        self.assertEqual(self.calls[4], ["spctl", "--status"])
        self.assertEqual(self.calls[5], ["spctl", "--assess", "--type", "execute", "--ignore-cache", "--no-cache", "--raw", app])
        self.assert_cleaned()

    def test_metadata_and_tool_failures_clean_up(self):
        for env in ({"VERSION": "1.9.15"}, {"VERSION": "v1.9.16"}, {"BUNDLE": "wrong.bundle"},
                    *({"FAIL": check} for check in ("attach", "signature", "identity", "notarization", "assessment"))):
            with self.subTest(env=env):
                self.log.unlink(missing_ok=True)
                result = self.run_verifier(**env)
                self.assertNotEqual(result.returncode, 0)
                self.assert_cleaned()

    def test_disabled_status_only_skips_policy(self):
        for code in ("0", "1"):
            for stderr in ("", "1"):
                with self.subTest(code=code, stderr=stderr):
                    self.log.unlink(missing_ok=True)
                    result = self.run_verifier(STATUS="assessments disabled", STATUS_CODE=code, STATUS_STDERR=stderr)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(sum(c[0] == "codesign" for c in self.calls), 3)
                    self.assertEqual([c for c in self.calls if c[0] == "spctl"], [["spctl", "--status"]])
                    self.assert_cleaned()
        for check in ("signature", "identity", "notarization"):
            with self.subTest(check=check):
                self.log.unlink(missing_ok=True)
                self.assertNotEqual(self.run_verifier(STATUS="assessments disabled", STATUS_CODE="1", FAIL=check).returncode, 0)
                self.assert_cleaned()

    def test_unknown_status_and_untrusted_policy_fail(self):
        cases = [{"STATUS": "unknown"}, {"STATUS_CODE": "1"},
                 {"STATUS": "assessments disabled", "STATUS_CODE": "2"},
                 {"STATUS": "assessments disabled", "STATUS_EXTRA": "1"},
                 {"STATUS_STDERR": "1"}]
        cases += [{"POLICY": p} for p in ("malformed", "negative", "string-verdict", "override", "authority-override", "malformed-override", "no-source")]
        for env in cases:
            with self.subTest(env=env):
                self.log.unlink(missing_ok=True)
                self.assertNotEqual(self.run_verifier(**env).returncode, 0)
                self.assert_cleaned()

    def test_detach_failure_is_not_success_and_preserves_mount(self):
        self.assertNotEqual(self.run_verifier(FAIL="detach").returncode, 0)
        self.assertEqual(self.calls[-1][0:2], ["hdiutil", "detach"])
        self.assertTrue((Path(self.calls[-1][2]) / "CaDoodle.app/Contents/Info.plist").exists())


if __name__ == "__main__":
    unittest.main()
