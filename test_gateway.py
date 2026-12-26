"""Runs the real commands and real git pushes on throwaway projects. python -m unittest"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import gateway

TOOL = Path(gateway.__file__).resolve()
GIT = os.environ.get("GATEWAY_TEST_GIT", "git")     # lets the tests use GitHub Desktop's own git
FAKE_AWS = "AKIA" + "ABCDEFGHIJKLMNOP"              # split, so the gate does not flag this file


class GatewayTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.priv, self.pub = self.root / "my app", self.root / "my app-public"
        self.assertEqual(self.tool("init").returncode, 0)
        self.write(self.priv, "app/page.js", "secret sauce = 42\n")
        self.write(self.priv, "_public/README.md", "# My app\n")
        self.write(self.priv, "docs/assets/a.svg", "<svg/>\n")
        self.write(self.priv, "CLAUDE.md", "how it works\n")
        self.rules(private=["CLAUDE.md", "app/**"])
        for f in (self.priv, self.pub):
            remote = self.root / (f.name + ".git")
            self.git(self.root, "init", "-q", "--bare", str(remote))
            self.git(f, "remote", "add", "origin", str(remote))

    def tool(self, *args):
        return subprocess.run([sys.executable, str(TOOL), args[0], str(self.priv), *args[1:]],
                              capture_output=True, text=True, encoding="utf-8")

    def git(self, cwd, *args):
        return subprocess.run([GIT, "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                              cwd=cwd, capture_output=True, text=True, encoding="utf-8")

    def write(self, base, path, text):
        (base / path).parent.mkdir(parents=True, exist_ok=True)
        (base / path).write_text(text, encoding="utf-8")

    def rules(self, **changes):
        f = self.priv / gateway.RULES
        f.write_text(json.dumps({**json.loads(f.read_text(encoding="utf-8")), **changes}), encoding="utf-8")

    def push(self, folder):
        self.git(folder, "add", "-A", "-f")
        self.git(folder, "commit", "-q", "-m", "x")
        return self.git(folder, "push", "origin", "main")

    def build(self):
        r = self.tool("build", "--approved")
        self.assertEqual(r.returncode, 0, r.stderr)

    def assertBlocked(self, r, text):
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("GATEWAY BLOCKED", r.stderr)
        self.assertIn(text, r.stderr)

    # building
    def test_only_public_files_are_written_and_can_be_pushed(self):
        self.build()
        self.assertEqual(gateway.listed(self.pub), ["README.md", "docs/assets/a.svg"])
        r = self.push(self.pub)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("nothing private found", r.stderr)

    def test_design_is_public_and_logic_is_swapped_for_a_stand_in(self):
        self.write(self.priv, "index.html", '<script src="logic/score.js"></script>')
        self.write(self.priv, "logic/score.js", "real rules")
        self.write(self.priv, "logic/weights.js", "real weights")
        self.write(self.priv, "_public/logic/score.js", "sample answer")
        self.rules(public=["index.html"], private=["CLAUDE.md", "app/**", "logic/**", "docs/**"])
        self.build()
        self.assertEqual(gateway.listed(self.pub), ["README.md", "index.html", "logic/score.js"])
        self.assertEqual((self.pub / "logic/score.js").read_text(), "sample answer")

    def test_preview_writes_nothing(self):
        r = self.tool("build")
        self.assertEqual(r.returncode, 0)
        self.assertEqual(gateway.listed(self.pub), [])

    def test_unlabelled_file_stops_build(self):
        self.write(self.priv, "scoring.py", "x")
        r = self.tool("build", "--approved")
        self.assertEqual(r.returncode, 1)
        self.assertIn("scoring.py", r.stdout)
        self.assertEqual(gateway.listed(self.pub), [])

    def test_key_or_private_word_stops_build(self):
        self.write(self.priv, "_public/README.md", "k " + FAKE_AWS)
        self.assertEqual(self.tool("build", "--approved").returncode, 1)
        self.write(self.priv, "_public/README.md", "uses the Banana Formula")
        self.rules(private_words=["banana formula"])
        self.assertEqual(self.tool("build", "--approved").returncode, 1)

    def test_hand_edits_and_strays_are_not_overwritten(self):
        self.build()
        self.write(self.pub, "README.md", "my edit")
        self.assertEqual(self.tool("build", "--approved").returncode, 1)
        self.assertEqual((self.pub / "README.md").read_text(), "my edit")

    def test_file_made_private_leaves_public_folder(self):
        self.build()
        self.rules(public=[], private=["CLAUDE.md", "app/**", "docs/**"])
        self.build()
        self.assertEqual(gateway.listed(self.pub), ["README.md"])

    # public gate
    def test_public_push_blocks_unapproved_file(self):
        self.build()
        self.write(self.pub, "app/page.js", "secret sauce")
        self.assertBlocked(self.push(self.pub), "app/page.js: not on the approved")

    def test_public_push_blocks_file_deleted_in_later_commit(self):
        self.build()
        self.write(self.pub, "app/page.js", "secret sauce")
        self.git(self.pub, "add", "-A")
        self.git(self.pub, "commit", "-q", "-m", "oops")
        (self.pub / "app/page.js").unlink()
        self.assertBlocked(self.push(self.pub), "app/page.js: not on the approved")

    def test_public_push_blocks_edit_after_approval(self):
        self.build()
        self.write(self.pub, "README.md", "new words")
        self.assertBlocked(self.push(self.pub), "changed since you approved")

    def test_windows_line_endings_are_not_an_edit(self):
        (self.priv / "_public/README.md").write_bytes(b"a\r\nb\r\n")
        self.git(self.pub, "config", "core.autocrlf", "true")
        self.build()
        r = self.push(self.pub)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_missing_rules_block(self):
        self.build()
        (self.priv / gateway.RULES).unlink()
        self.assertBlocked(self.push(self.pub), "is missing")

    # private gate
    def test_private_push_needs_a_repo_known_to_be_private(self):
        self.assertBlocked(self.push(self.priv), "Could not confirm")

    def test_private_push_works_when_trusted_but_never_with_keys(self):
        self.rules(trusted_private_remotes=[str(self.root / "my app.git")])
        r = self.push(self.priv)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.write(self.priv, ".env.local", "A=1")
        self.write(self.priv, "app/k.js", FAKE_AWS)
        r = self.push(self.priv)
        self.assertBlocked(r, ".env.local: must never")
        self.assertIn("app/k.js: AWS key", r.stderr)

    def test_private_folder_to_public_repo_is_blocked(self):
        self.git(self.priv, "add", "-A")
        self.git(self.priv, "commit", "-q", "-m", "x")
        sha = self.git(self.priv, "rev-parse", "HEAD").stdout.strip()
        old = os.getcwd()
        os.chdir(self.priv)
        try:
            line = [f"refs/heads/main {sha} refs/heads/main {'0' * 40}"]
            with mock.patch.object(gateway, "visibility", return_value="public"):
                with self.assertRaisesRegex(gateway.Stop, "repo is PUBLIC"):
                    gateway.gate("origin", "https://github.com/a/b.git", line)
            with mock.patch.object(gateway, "visibility", return_value="private"):
                gateway.gate("origin", "https://github.com/a/b.git", line)
        finally:
            os.chdir(old)

    # labels
    def test_label_order(self):
        rules = {**gateway.DEFAULT_RULES, "public": ["data/sample.json", "src/**"]}
        for path, want in {"data/sample.json": "public", "data/real.json": "private",
                           "src/a.js": "public", "src/system_prompt.md": "private", "claude.md": "private",
                           "src/.env.local": "never", ".env.example": "unlabelled", "x.py": "unlabelled"}.items():
            self.assertEqual(gateway.label(path, rules), want, path)


if __name__ == "__main__":
    unittest.main()
