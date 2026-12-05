#!/usr/bin/env python3
"""Unit tests for stale-images.py, without network or Docker."""

import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_spec = importlib.util.spec_from_file_location("stale_images", os.path.join(ROOT, "stale-images.py"))
si = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(si)

with open(si.WORKFLOW) as f:
    WORKFLOW_TEXT = f.read()


class ParseTests(unittest.TestCase):
    def setUp(self):
        self.targets = si.parse_targets(WORKFLOW_TEXT)

    def test_every_dispatch_option_is_a_target_with_a_dir_and_images(self):
        block = WORKFLOW_TEXT.split("options:", 1)[1].split("ref:", 1)[0]
        options = re.findall(r"^\s+- ([a-z0-9.-]+)$", block, re.M)
        self.assertTrue(options)
        self.assertEqual(sorted(options), sorted(self.targets))
        for t, v in self.targets.items():
            self.assertTrue(v["dir"].startswith("builds/"), t)
            self.assertTrue(os.path.isdir(os.path.join(ROOT, v["dir"])), t)
            self.assertTrue(v["images"], t)
            if v["ref"]:
                self.assertTrue(v["repo"].startswith("https://"), t)

    def test_sources_come_from_the_target_then_its_config(self):
        d14 = self.targets["moq-rs-draft-14"]
        self.assertEqual((d14["repo"], d14["ref"]),
                         ("https://github.com/cloudflare/moq-rs", "draft-ietf-moq-transport-14"))
        with open(os.path.join(ROOT, "builds/xquic/config.json")) as f:
            self.assertEqual(self.targets["xquic"]["ref"], json.load(f)["default_ref"])
        self.assertEqual(self.targets["imquic-relay"]["ref"], "main")
        self.assertEqual(self.targets["moq-dev-rs-client"]["ref"], "")

    def test_jq_default_ref_and_shared_cases(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, "builds/x"))
            with open(os.path.join(root, "builds/x/config.json"), "w") as f:
                json.dump({"repository": "https://example.test/x", "default_ref": "dev"}, f)
            text = """
          case "$IMPL" in
            x-a|x-b)
              REF="${REF:-$(jq -r '.default_ref' builds/x/config.json)}"
              echo 'images=[{"local":"x:latest","ghcr":"ghcr.io/o/x"}]' >> "$GITHUB_OUTPUT"
              ;;
          esac
          case "${{ inputs.implementation }}" in
            x-a|x-b) IMPL_DIR="builds/x" ;;
          esac
"""
            t = si.parse_targets(text, root)
        self.assertEqual(t["x-a"], t["x-b"])
        self.assertEqual(t["x-a"], {"repo": "https://example.test/x", "ref": "dev",
                                    "images": ["ghcr.io/o/x"], "dir": "builds/x"})


LS = ("1111111111111111111111111111111111111111\trefs/heads/main\n"
      "2222222222222222222222222222222222222222\trefs/tags/v1\n"
      "3333333333333333333333333333333333333333\trefs/tags/v1^{}\n")


class ResolveTests(unittest.TestCase):
    def test_branch_peeled_tag_commit_and_missing(self):
        lister = lambda repo, ref: LS  # noqa: E731
        self.assertEqual(si.resolve("r", "main", lister)[:4], "1111")
        self.assertEqual(si.resolve("r", "v1", lister)[:4], "3333")
        self.assertEqual(si.resolve("r", "abcdef1", lister), "abcdef1")
        self.assertEqual(si.resolve("r", "gone", lambda r, f: ""), "")


class StaleTests(unittest.TestCase):
    TARGETS = {
        "fresh": {"repo": "r", "ref": "main", "images": ["i/a", "i/b"], "dir": "builds/f"},
        "moved": {"repo": "r", "ref": "main", "images": ["i/c", "i/d"], "dir": "builds/m"},
        "gone": {"repo": "r", "ref": "deleted", "images": ["i/e"], "dir": "builds/g"},
        "local": {"repo": "r", "ref": "", "images": ["i/f"], "dir": "builds/l"},
    }

    def test_source_check(self):
        tags = {("i/a", "1111111"), ("i/b", "1111111"), ("i/c", "1111111")}
        rows = si.stale_by_source(self.TARGETS, lambda r, f: LS if f == "main" else "",
                                  lambda image, tag: (image, tag) in tags)
        self.assertEqual(rows, [("fresh", "current", "1111111"), ("gone", "unresolved", ""),
                                ("local", "runner", ""), ("moved", "stale", "1111111")])

    def test_change_check_skips_markdown(self):
        with tempfile.TemporaryDirectory() as root:
            git = lambda *a: subprocess.run(["git", *a], cwd=root, check=True,  # noqa: E731
                                            capture_output=True)
            git("init", "-q")
            for d in ("builds/f", "builds/m", "builds/l"):
                os.makedirs(os.path.join(root, d))
                open(os.path.join(root, d, "build.sh"), "w").close()
            git("add", ".")
            git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "a")
            with open(os.path.join(root, "builds/m/build.sh"), "w") as f:
                f.write("x\n")
            with open(os.path.join(root, "builds/f/README.md"), "w") as f:
                f.write("x\n")
            git("add", ".")
            git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "b")
            rows = dict((t, s) for t, s, _ in si.stale_by_change(self.TARGETS, "HEAD~1", root))
        self.assertEqual(rows, {"fresh": "current", "moved": "stale", "gone": "current",
                                "local": "current"})


class MainTests(unittest.TestCase):
    def test_no_change_writes_an_empty_target_list(self):
        with tempfile.NamedTemporaryFile("r", suffix=".out") as out:
            subprocess.run([sys.executable, os.path.join(ROOT, "stale-images.py"),
                            "--changed-since", "HEAD", "--output", out.name],
                           cwd=ROOT, check=True, capture_output=True)
            self.assertEqual(out.read(), "targets=[]\n")


if __name__ == "__main__":
    unittest.main()
