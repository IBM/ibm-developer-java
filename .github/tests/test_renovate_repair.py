"""Local Git repositories, recorded event shapes and no external API calls."""

import contextlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch as mock

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import renovate_repair as policy


def script(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


bob = script("bob-repair-context")
publisher = script("publish-renovate-repair")
NATIVE = "regulatory-change-assistant/src/main/docker/Dockerfile.native"
JVM = "alloy-pgvector-integration/src/main/docker/Dockerfile.jvm"
OLD = "9.9-1797496055"
NEW = "9.9-1797914194"


def dockerfile(tag=NEW, image="ubi-minimal"):
    return f"FROM registry.access.redhat.com/ubi9/{image}:{tag}\nWORKDIR /work\nUSER 1001\n"


class RepairPolicyTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(contextlib.chdir(self.enterContext(tempfile.TemporaryDirectory())))
        self.enterContext(mock.dict(os.environ, GITHUB_REPOSITORY=policy.REPOSITORY, GITHUB_EVENT_PATH=".git/event",
                                    GITHUB_OUTPUT=".git/out", GITHUB_STEP_SUMMARY=".git/summary",
                                    BOB_API_KEY="test-value"))
        policy.git("init", "-q")
        policy.git("config", "user.name", "Policy Test")
        policy.git("config", "user.email", "test@example.invalid")
        policy.git("config", "commit.gpgsign", "false")
        policy.git("config", "core.filemode", "true")
        for path, image in policy.IMAGES.items():
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            Path(path).write_text(dockerfile(OLD) if image["kind"] == "native"
                                  else dockerfile("1.24-9", "openjdk-" + image["java"]))
        self.base = self.commit("baseline")
        Path(NATIVE).write_text(dockerfile())
        self.head = self.commit("Renovate")
        repo = {"full_name": policy.REPOSITORY}
        self.pr = {"number": 17, "draft": False, "state": "open", "labels": [],
                   "user": {"id": 29139614, "login": "renovate[bot]"},
                   "base": {"repo": repo, "ref": "main", "sha": self.base},
                   "head": {"repo": repo, "ref": policy.BRANCH, "sha": self.head}}
        self.run = {"id": 42, "run_number": 3, "run_attempt": 1, "head_sha": self.head,
                    "head_repository": repo, "head_branch": policy.BRANCH, "pull_requests": [self.pr],
                    "status": "completed", "conclusion": "failure"}
        Path(".git/event").write_text(json.dumps({"workflow_run": self.run}))
        self.candidate = {NATIVE: dockerfile().replace("/work", "/app")}
        self.data = json.dumps(self.candidate).encode()

    def commit(self, msg):
        policy.git("add", "-A")
        policy.git("commit", "-qm", msg)
        return policy.git("rev-parse", "HEAD").decode().strip()

    def test_select_one_or_all_six(self):
        self.assertEqual(policy.select_checks({"pull_request": self.pr}, self.head), ([NATIVE], False))
        for path in policy.IMAGES:
            p = Path(path)
            p.write_text(p.read_text().replace(OLD, NEW).replace("1.24-9", "1.24-10"))
        self.assertCountEqual(policy.allowed_update_files(self.base, self.commit("group")), policy.IMAGES)
        self.assertEqual(len(json.loads(policy.matrix(policy.IMAGES))), 6)

    def test_alloy_native_rebuild_selects_only_java_25_native(self):
        path = "alloy-pgvector-integration/src/main/docker/Dockerfile.native"
        Path(path).write_text(dockerfile())
        head = self.commit("Alloy native rebuild")
        self.pr["base"]["sha"] = self.head
        self.pr["head"]["sha"] = head
        paths, check_bob = policy.select_checks({"pull_request": self.pr}, head)
        self.assertFalse(check_bob)
        self.assertEqual(paths, [path])
        self.assertEqual(json.loads(policy.matrix(paths)), [
            {"project": "alloy-pgvector-integration", "kind": "native", "java": "25"}
        ])

    def test_native_micro_image_cannot_join_the_group(self):
        path = Path("alloy-pgvector-integration/src/main/docker/Dockerfile.native-micro")
        path.write_text(dockerfile(OLD))
        base = self.commit("manual micro image")
        path.write_text(dockerfile())
        with self.assertRaises(ValueError):
            policy.allowed_update_files(base, self.commit("unsupported rebuild"))

    def test_manual_baseline_ordinary_pr_and_docs(self):
        self.assertEqual(policy.select_checks({}, self.head), (list(policy.IMAGES), True))
        self.assertEqual(policy.select_checks({"before": self.base}, self.head), ([NATIVE], False))
        Path("README.md").write_text("Notes")
        self.assertEqual(policy.select_checks({"before": self.head}, self.commit("docs")), ([], False))

    def test_automation_changes_check_bob_and_all_images(self):
        for path in (policy.BOB_ACTION, ".github/workflows/renovate-bob.yml", ".github/scripts/run-bob.sh",
                     "renovate.json"):
            base = policy.git("rev-parse", "HEAD").decode().strip()
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            Path(path).write_text("new config")
            self.assertEqual(policy.select_checks({"before": base}, self.commit(path)), (list(policy.IMAGES), True))

    def test_setup_node_update_requires_a_verified_same_major_pin_and_no_other_edits(self):
        action = Path(policy.BOB_ACTION)
        action.parent.mkdir(parents=True)
        old = f"    - uses: actions/setup-node@{'a' * 40} # v7.2.0\n"
        action.write_text(old)
        base = self.commit("current action")
        self.pr["base"]["sha"] = base
        self.pr["head"]["ref"] = policy.NODE_BRANCH

        def select(text):
            action.write_text(text)
            head = self.commit("setup-node")
            self.pr["head"]["sha"] = head
            return policy.select_checks({"pull_request": self.pr}, head)

        pin = old.replace("a" * 40, "b" * 40)
        with mock.object(policy, "api", return_value={"sha": "b" * 40}) as lookup:
            for version in ("7.2.1", "7.3.0"):
                self.assertEqual(select(pin.replace("7.2.0", version)), (list(policy.IMAGES), True))
                lookup.assert_called_with(f"repos/actions/setup-node/commits/v{version}")
            valid = pin.replace("7.2.0", "7.3.1")
            for invalid in (pin, pin.replace("7.2.0", "8.0.0"), pin.replace("7.2.0", "7.1.0"),
                            valid.replace("b" * 40, "c" * 40), valid.replace("b" * 40, "v7.3.1"),
                            valid + "    - run: echo extra\n"):
                with self.assertRaises(ValueError):
                    select(invalid)
            Path("another-file").write_text("unexpected")
            with self.assertRaises(ValueError):
                select(valid)

    def test_reject_mixed_update_and_changed_mode(self):
        Path(NATIVE).chmod(0o755)
        with self.assertRaises(ValueError):
            policy.allowed_update_files(self.base, self.commit("mode"))
        Path(NATIVE).chmod(0o644)
        Path("pom.xml").write_text("<project/>")
        with self.assertRaises(ValueError):
            policy.allowed_update_files(self.base, self.commit("mixed"))

    def test_reject_other_stream_image_rollback_or_added_command(self):
        for text in (dockerfile("9.10-1797914194"), dockerfile("9.9-1797315903"), dockerfile(NEW, "openjdk-25"),
                     dockerfile() + "RUN true\n"):
            Path(NATIVE).write_text(text)
            with self.assertRaises(ValueError):
                policy.allowed_update_files(self.base, self.commit("invalid"))

    def test_reject_wrong_author_fork_and_closed_pr(self):
        for changed in ({"state": "closed"}, {"user": {"id": 1, "login": "renovate[bot]"}},
                        {"head": {**self.pr["head"], "repo": {"full_name": "other/fork"}}}):
            with self.assertRaises(ValueError):
                policy.check_pr({**self.pr, **changed})

    def test_reject_new_commit_passing_rerun_or_more_recent_run(self):
        for pr, run in (({**self.pr, "head": {**self.pr["head"], "sha": self.base}}, self.run),
                        (self.pr, {**self.run, "conclusion": "success", "run_attempt": 2}),
                        (self.pr, {**self.run, "id": 45, "run_number": 4})):
            with mock.object(policy, "api", side_effect=[pr, {"total_count": 1, "workflow_runs": [run]}]), \
                    self.assertRaises(ValueError):
                policy.load_update()

    def test_candidate_keeps_update_without_touching_checkout(self):
        tree = policy.candidate_tree(self.head, [NATIVE], self.data)
        self.assertEqual(policy.git("show", f"{tree}:{NATIVE}").decode(), self.candidate[NATIVE])
        self.assertEqual(policy.git("status", "--porcelain"), b"")
        self.assertEqual(tree, policy.candidate_tree(self.head, [NATIVE], self.data))

    def test_reject_steps_outside_scope_and_invalid_files(self):
        for files in ({}, {JVM: dockerfile()}, {"pom.xml": "x"}, {".github/workflows/runtime.yml": "x"},
                      {NATIVE: dockerfile(OLD)}, {NATIVE: dockerfile() + "FROM ubuntu\n"},
                      {NATIVE: dockerfile().replace("USER 1001", "USER root")},
                      {NATIVE: dockerfile() + "\0"}, {NATIVE: dockerfile() + "x" * 13000}):
            with self.assertRaises(ValueError):
                policy.candidate_tree(self.head, [NATIVE], json.dumps(files).encode())

    def test_mark_once_before_bob_and_validate_response(self):
        job = {"name": "Runtime (regulatory-change-assistant, native)", "run_id": 42, "head_sha": self.head,
               "conclusion": "failure", "steps": [{"name": bob.STEP, "conclusion": "failure"}]}
        folder = Path(".git")
        labels = [{"name": policy.ATTEMPT}]
        with mock.object(bob, "load_update", return_value=(self.run, self.pr, [NATIVE])), \
                mock.object(bob, "api", side_effect=[{"jobs": [job]}, [], labels[0], labels]) as api, \
                mock.object(bob, "evidence", return_value=["permission denied"]):
            bob.prepare(folder)
            self.pr["labels"] = labels
            bob.prepare(folder)
            self.assertEqual(api.call_count, 4)
            self.assertIn("POST", api.call_args.args)
            self.assertEqual(Path(".git/out").read_text().count("ready=true"), 1)
        os.environ["HEAD_SHA"] = self.head
        for files in ({}, self.candidate):
            reply = {"summary": "Check <permissions>", "files": files}
            result = {"type": "result", "status": "success", "last_message": json.dumps(reply)}
            (folder / "result.json").write_text(json.dumps(result))
            bob.extract(folder)
            self.assertEqual((folder / "candidate.json").exists(), bool(files))
        self.assertIn("&lt;permissions&gt;", Path(".git/summary").read_text())
        self.assertIn("tree=" + policy.candidate_tree(self.head, [NATIVE], self.data), Path(".git/out").read_text())

    def test_publisher_requires_tested_tree_and_skips_duplicate_draft(self):
        path = Path(".git/candidate.json")
        path.write_bytes(self.data)
        with mock.object(publisher, "load_update", return_value=(self.run, self.pr, [NATIVE])), \
                mock.object(publisher, "api", return_value=[{"html_url": "existing"}]) as api, \
                mock.object(publisher, "git") as git:
            os.environ["TESTED_TREE"] = self.base
            with self.assertRaises(ValueError):
                publisher.publish(path)
            api.assert_not_called()
            os.environ["TESTED_TREE"] = policy.candidate_tree(self.head, [NATIVE], self.data)
            publisher.publish(path)
            self.assertIn("state=all", api.call_args.args[0])
            git.assert_not_called()

    def test_publisher_targets_only_a_new_draft_and_keeps_the_renovate_parent(self):
        path = Path(".git/candidate.json")
        path.write_bytes(self.data)
        tree = policy.candidate_tree(self.head, [NATIVE], self.data)
        os.environ.update(TESTED_TREE=tree, GITHUB_RUN_ID="51")
        with mock.object(publisher, "load_update", return_value=(self.run, self.pr, [NATIVE])), \
                mock.object(publisher, "api", return_value=[]), \
                mock.object(publisher, "git", side_effect=[b"", b"commit", b""]) as git, \
                mock.object(publisher, "subprocess") as cli:
            cli.check_output.return_value = b'{"html_url":"draft"}'
            publisher.publish(path)
            self.assertEqual(git.call_args_list[1].args, ("commit-tree", tree, "-p", self.head))
            self.assertIn(b"Signed-off-by: github-actions[bot]", git.call_args_list[1].kwargs["input"])
            self.assertEqual(git.call_args.args[-1], "commit:refs/heads/bob/renovate-17")
            body = json.loads(cli.check_output.call_args.kwargs["input"])
            self.assertEqual((body["base"], body["head"], body["draft"]), ("main", "bob/renovate-17", True))


if __name__ == "__main__":
    unittest.main()
