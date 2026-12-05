#!/usr/bin/env python3
"""Unit tests for pr-smoke.py: peer choice, planning, images and the run checks."""

import importlib.util
import os
import subprocess
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_spec = importlib.util.spec_from_file_location("pr_smoke", os.path.join(ROOT, "pr-smoke.py"))
ps = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ps)


def impl(drafts, client=None, relay=None, remote=None, build=None):
    roles = {}
    if client is not None:
        roles["client"] = {"docker": {"image": client}} if client else {}
    if relay is not None or remote is not None:
        roles["relay"] = {}
        if relay:
            roles["relay"]["docker"] = {"image": relay}
            if build:
                roles["relay"]["docker"]["build"] = build
        if remote is not None:
            roles["relay"]["remote"] = remote
    return {"draft_versions": [f"draft-{d}" for d in drafts], "roles": roles}


REG = {
    "new-client": impl([18, 22], client="ghcr.io/x/new-client"),
    "new-relay": impl([22], remote=[{"url": "https://r.example", "transport": "webtransport"}]),
    "dead-relay": impl([22], remote=[{"url": "https://d.example", "status": "inactive"}]),
    "relay-a": impl([22], relay="ghcr.io/x/relay-a"),
    "relay-b": impl([18], relay="relay-b:latest",
                    build={"dockerfile": "adapters/b/Dockerfile.relay", "context": "adapters/b"}),
    "relay-c": impl([22], relay="ghcr.io/x/relay-c"),
    "relay-16": impl([16], relay="ghcr.io/x/relay-16"),
    "remote-only": impl([22], remote=[{"url": "https://o.example"}]),
    "client-a": impl([22], client="ghcr.io/x/client-a"),
    "client-b": impl([18, 22], client="ghcr.io/x/client-b"),
    "both": impl([22], client="ghcr.io/x/both-c", relay="ghcr.io/x/both-r"),
}

SCORE = {("relay", "relay-a"): 50, ("relay", "relay-b"): 80, ("relay", "relay-c"): 50,
         ("relay", "relay-16"): 99, ("relay", "remote-only"): 99, ("relay", "both"): 10,
         ("client", "client-a"): 30, ("client", "client-b"): 40, ("client", "both"): 0}


class PeerTests(unittest.TestCase):
    def test_scores_sum_passes_per_role(self):
        stats = {"rows": [["c", "r", "docker", 22, "reported", "pass", 5, 1, 0, [], []],
                          ["c", "s", "docker", 22, "reported", "fail", 2, 3, 0, [], []]]}
        self.assertEqual(ps.scores(stats),
                         {("client", "c"): 7, ("relay", "r"): 5, ("relay", "s"): 2})

    def test_relays_for_a_client_share_a_draft_and_run_in_docker(self):
        # relay-16 shares no draft; remote-only has no image; ties break by name.
        self.assertEqual(ps.pick_peers(REG, "new-client", "client", SCORE, n=3),
                         ["relay-b", "relay-a", "relay-c"])

    def test_peers_with_no_passes_are_left_out(self):
        self.assertEqual(ps.pick_peers(REG, "new-relay", "relay", SCORE), ["client-b", "client-a"])
        self.assertEqual(ps.pick_peers(REG, "client-a", "client", {}), [])

    def test_an_implementation_is_not_its_own_peer(self):
        self.assertNotIn("both", ps.pick_peers(REG, "both", "client", SCORE, n=9))
        self.assertNotIn("both", ps.pick_peers(REG, "both", "relay", SCORE, n=9))


class PlanTests(unittest.TestCase):
    def test_client_pairs_run_docker_only_and_relay_pairs_every_mode(self):
        pairs, warnings = ps.plan(REG, ["new-client", "new-relay"], SCORE)
        self.assertEqual(pairs, [
            ("new-client", "client", "new-client", "relay-b", True),
            ("new-client", "client", "new-client", "relay-a", True),
            ("new-relay", "relay", "client-b", "new-relay", False),
            ("new-relay", "relay", "client-a", "new-relay", False)])
        self.assertEqual(warnings, [])

    def test_a_relay_with_only_inactive_endpoints_is_not_runnable(self):
        pairs, warnings = ps.plan(REG, ["dead-relay"], SCORE)
        self.assertEqual(pairs, [])
        self.assertIn("nothing runnable", warnings[0])

    def test_no_peer_is_a_warning(self):
        pairs, warnings = ps.plan(REG, ["client-a"], {})
        self.assertEqual(pairs, [])
        self.assertIn("no reference relay", warnings[0])


class Done:
    def __init__(self, code):
        self.returncode = code


class ImageTests(unittest.TestCase):
    def test_pulls_ghcr_builds_adapters_and_warns_on_the_rest(self):
        reg = dict(REG, local=impl([22], client="local-client:latest"))
        cmds = []

        def run(cmd, **kw):
            cmds.append(cmd)
            return Done(1 if "ghcr.io/x/client-a" in cmd else 0)

        warnings = ps.prepare_images(reg, {("relay-b", "relay"), ("client-a", "client"),
                                           ("local", "client"), ("new-relay", "relay")}, run)
        self.assertEqual(cmds, [
            ["docker", "pull", "-q", "ghcr.io/x/client-a"],
            ["docker", "build", "-q", "-t", "relay-b:latest", "-f",
             "adapters/b/Dockerfile.relay", "adapters/b"]])
        self.assertEqual(len(warnings), 2)
        self.assertIn("docker pull", warnings[0])
        self.assertIn("local-client:latest", warnings[1])


class EvaluateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="pr-smoke-")
        self.addCleanup(self.tmp.cleanup)

    def run_of(self, client, relay, status, tap, mode="docker"):
        with open(os.path.join(self.tmp.name, f"{client}_to_{relay}_{mode}.log"), "w") as f:
            f.write(tap)
        r = {"client": client, "relay": relay, "mode": mode, "status": status,
             "version": "draft-22"}
        return ps.pd.make_run(r, ps.pd.file_reader(self.tmp.name), "", REG, False)

    @staticmethod
    def tap(*results, version=None):
        lines = []
        for i, ok in enumerate(results, 1):
            lines.append(f"{'' if ok else 'not '}ok {i} - test-{i}")
        if version:
            lines += ["  ---", f"  {version}", "  ..."]
        return "\n".join(lines) + "\n"

    def test_reported_registered_draft_passes(self):
        run = self.run_of("client-b", "relay-a", "pass", self.tap(True, version='moqt_version: "moqt-22"'))
        errors, warnings, rows = ps.evaluate(REG, "client-b", "client", [run])
        self.assertEqual((errors, warnings), ([], []))
        self.assertIn("| 1 / 0 / 0 |", rows[0])

    def test_reported_draft_outside_both_registrations_fails(self):
        run = self.run_of("client-b", "relay-a", "pass", self.tap(True, version='moqt_version: "moqt-20"'))
        errors, _, _ = ps.evaluate(REG, "client-b", "client", [run])
        self.assertEqual(len(errors), 1)
        self.assertIn("draft-20, not one both register (draft-22)", errors[0])

    def test_unreported_draft_and_moq_lite_warn(self):
        quiet = self.run_of("client-b", "relay-a", "pass", self.tap(True))
        lite = self.run_of("client-a", "relay-a", "pass",
                           self.tap(True, version='negotiated: "moq-lite-02"'))
        errors, warnings, _ = ps.evaluate(REG, "relay-a", "relay", [quiet, lite])
        self.assertEqual(errors, [])
        self.assertIn("no negotiated draft reported", warnings[0])
        self.assertIn("moq-lite-02", warnings[1])

    def test_no_passing_pair_fails_the_role(self):
        runs = [self.run_of("client-b", "relay-a", "fail", self.tap(False)),
                self.run_of("client-b", "relay-c", "timeout", "")]
        errors, _, _ = ps.evaluate(REG, "client-b", "client", runs)
        self.assertEqual(errors, ["`client-b` client: no reference pair passed a test"])

    def test_one_passing_pair_is_enough(self):
        runs = [self.run_of("client-b", "relay-a", "fail", self.tap(False)),
                self.run_of("client-b", "relay-c", "pass", self.tap(True))]
        errors, _, _ = ps.evaluate(REG, "client-b", "client", runs)
        self.assertEqual(errors, [])

    def test_skipped_runs_warn_without_failing(self):
        r = {"client": "client-b", "relay": "relay-a", "mode": "docker", "status": "skip",
             "skip_reason": "relay image unavailable: ghcr.io/x/relay-a"}
        run = ps.pd.make_run(r, ps.pd.file_reader(self.tmp.name), "", REG, False)
        errors, warnings, _ = ps.evaluate(REG, "client-b", "client", [run])
        self.assertEqual(errors, [])
        self.assertIn("relay image unavailable", warnings[0])
        self.assertIn("no pair ran", warnings[1])


class ListChangedTests(unittest.TestCase):
    def test_list_changed_runs(self):
        r = subprocess.run([os.path.join(ROOT, "validate-registration.sh"), "--impl", "moqx",
                            "--list-changed"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout), (0, "moqx\n"))


if __name__ == "__main__":
    unittest.main()
