"""Shared runtime matrix and trust checks for the UBI rebuild workflow."""

import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.parse import urlencode

REPOSITORY = "IBM/ibm-developer-java"
BRANCH = "renovate/ubi-rebuilds"
NODE_BRANCH = "renovate/setup-node"
BOB_ACTION = ".github/actions/setup-bob/action.yml"
NODE_PIN = re.compile(rb"^    - uses: actions/setup-node@([0-9a-f]{40}) # v(\d+\.\d+\.\d+)$", re.M)
ATTEMPT = "bob-attempted"
JAVA = {"alloy-pgvector-integration": "25", "regulatory-change-assistant": "21"}
IMAGES = {
    f"{project}/src/main/docker/Dockerfile.{kind}": {"project": project, "kind": kind, "java": java}
    for project, java in JAVA.items() for kind in ("jvm", "legacy-jar", "native")
}
FROM = re.compile(rb"^FROM registry\.access\.redhat\.com/ubi9/([\w-]+):(\d+\.\d+)-(\d+)$", re.M)


def git(*args, **kwargs):
    return subprocess.check_output(["git", "-c", "core.hooksPath=/dev/null", *args], **kwargs)


def api(endpoint, *args):
    return json.loads(subprocess.check_output(["gh", "api", endpoint, *args]))


def output(name, value):
    with open(os.environ["GITHUB_OUTPUT"], "a") as out:
        print(f"{name}={value}", file=out)


def matrix(paths):
    return json.dumps([IMAGES[p] for p in sorted(paths)], separators=(",", ":"))


def allowed_update_files(base, head):
    """Only numeric rebuilds of the same image and stream, with no other changes."""
    records = git("diff-tree", "-r", "--raw", "--no-renames", "-z", base, head).split(b"\0")
    paths = []
    for metadata, raw_path in zip(records[:-1:2], records[1:-1:2]):
        path = raw_path.decode()
        old_mode, new_mode, _, _, status = metadata.split()
        if path not in IMAGES or (old_mode, new_mode, status) != (b":100644", b"100644", b"M"):
            raise ValueError("Unexpected change in the UBI rebuild PR.")
        before, after = (git("show", f"{rev}:{path}") for rev in (base, head))
        (old,), (new,) = FROM.findall(before), FROM.findall(after)
        image = "ubi-minimal" if IMAGES[path]["kind"] == "native" else "openjdk-" + IMAGES[path]["java"]
        if (old[0].decode() != image or old[:2] != new[:2] or int(old[2]) >= int(new[2])
                or FROM.sub(b"FROM", before) != FROM.sub(b"FROM", after)):
            raise ValueError(f"Expected a newer build of the same Red Hat image in {path}.")
        paths.append(path)
    if not paths:
        raise ValueError("Missing UBI rebuild.")
    return paths


def check_pr(pr, branch=BRANCH):
    if (pr["state"] != "open" or pr["user"]["id"] != 29139614 or pr["user"]["login"] != "renovate[bot]"
            or any(pr[side]["repo"]["full_name"] != REPOSITORY for side in ("base", "head"))
            or pr["base"]["ref"] != "main" or pr["head"]["ref"] != branch):
        raise ValueError("Expected an open upstream Renovate PR on the designated branch.")


def check_node_pin(base, head):
    """Only allow the setup-node pin and its version comment to advance together."""
    if git("diff", "--name-status", "--no-renames", base, head) != f"M\t{BOB_ACTION}\n".encode():
        raise ValueError("Expected only the Bob setup action to change.")
    if git("diff", "--summary", base, head):
        raise ValueError("Unexpected action file mode change.")
    before, after = (git("show", f"{rev}:{BOB_ACTION}") for rev in (base, head))
    (old,), (new,) = NODE_PIN.findall(before), NODE_PIN.findall(after)
    previous, current = (tuple(map(int, tag.split(b"."))) for _, tag in (old, new))
    if (previous[0] != current[0] or previous >= current or old[0] == new[0]
            or NODE_PIN.sub(b"PIN", before) != NODE_PIN.sub(b"PIN", after)):
        raise ValueError("Only a setup-node minor or patch update is eligible.")
    tag = "v" + new[1].decode()
    release = api(f"repos/actions/setup-node/commits/{tag}")
    if release["sha"] != new[0].decode():
        raise ValueError(f"Pin does not match actions/setup-node {tag}.")


def select_checks(event, revision):
    """Return the affected images and whether the Bob CLI must be checked."""
    pr = event.get("pull_request")
    if pr and pr["head"]["ref"] == BRANCH:
        check_pr(pr)
        return allowed_update_files(pr["base"]["sha"], pr["head"]["sha"]), False
    if pr and pr["head"]["ref"] == NODE_BRANCH:
        check_pr(pr, NODE_BRANCH)
        check_node_pin(pr["base"]["sha"], pr["head"]["sha"])
        return list(IMAGES), True
    base = pr["base"]["sha"] if pr else event.get("before") or event.get("merge_group", {}).get("base_sha")
    if not base or base == "0" * 40:
        return list(IMAGES), True  # Manual baseline.
    changed = set(git("diff", "--name-only", "--no-renames", "-z", base, revision).decode().split("\0"))
    if any(p.startswith((".github/actions/", ".github/scripts/", ".github/workflows/"))
           or p == "renovate.json" for p in changed):
        return list(IMAGES), True
    # A Dockerfile edit needs just that format. Application changes affect every format in its sample.
    return [p for p, item in IMAGES.items() if p in changed or any(
        name.startswith(item["project"] + "/") and "/src/main/docker/" not in name
        and not name.endswith(".md") for name in changed)], False


def load_update():
    """Check the live PR and latest run again before spending money or publishing."""
    run = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())["workflow_run"]
    link, = run["pull_requests"]
    number, base, head = int(link["number"]), link["base"]["sha"], run["head_sha"]
    if (os.environ["GITHUB_REPOSITORY"] != REPOSITORY or run["head_repository"]["full_name"] != REPOSITORY
            or run["head_branch"] != BRANCH or link["head"]["sha"] != head
            or not all(re.fullmatch(r"[a-f0-9]{40}", sha) for sha in (base, head))):
        raise ValueError("Invalid repair input.")
    repo = f"repos/{REPOSITORY}"
    pr = api(f"{repo}/pulls/{number}")
    check_pr(pr)
    if pr["draft"] or pr["base"]["sha"] != base or pr["head"]["sha"] != head:
        raise ValueError("The PR changed since the failed run.")
    query = urlencode({"event": "pull_request", "branch": BRANCH, "head_sha": head, "per_page": 100})
    runs = api(f"{repo}/actions/workflows/runtime.yml/runs?{query}")
    latest = max((r for r in runs["workflow_runs"] if r["head_repository"]["full_name"] == REPOSITORY),
                 key=lambda r: r["run_number"])
    if (runs["total_count"] > 100 or latest["id"] != run["id"] or latest["run_attempt"] != run["run_attempt"]
            or latest["status"] != "completed" or latest["conclusion"] != "failure"):
        raise ValueError("The failure is no longer current.")
    if api(f"{repo}/compare/{base}...{head}")["status"] != "ahead":
        raise ValueError("Wait for Renovate to rebase the update.")
    git("fetch", "--no-tags", "--no-recurse-submodules", "--depth=1",
        f"https://github.com/{REPOSITORY}.git", base, head)
    return run, pr, allowed_update_files(base, head)


def candidate_tree(head, paths, data):
    """Build the candidate in a temporary Git index, never in the privileged checkout."""
    if len(data) > 48 * 1024:
        raise ValueError("Oversized repair.")
    files = json.loads(data)
    if not isinstance(files, dict) or not files or not files.keys() <= set(paths) & IMAGES.keys():
        raise ValueError("Only updates to the selected Dockerfiles are allowed.")
    with tempfile.TemporaryDirectory() as temp:
        env = dict(os.environ, GIT_INDEX_FILE=f"{temp}/index")
        git("read-tree", head, env=env)
        for path, content in files.items():
            before = git("show", f"{head}:{path}")
            if not isinstance(content, str) or any(not c.isprintable() and c not in "\t\n" for c in content):
                raise ValueError("Expected Dockerfile text.")
            after = content.encode()
            protected = re.compile(rb"^[ \t]*(?:FROM|USER)\b[^\n]*", re.I | re.M)
            if (before == after or len(after) > 12 * 1024 or len(FROM.findall(before)) != 1
                    or protected.findall(before) != protected.findall(after)):
                raise ValueError("The repair must preserve the updated base image and runtime user.")
            blob = git("hash-object", "-w", "--stdin", input=after).decode().strip()
            git("update-index", "--add", "--cacheinfo", "100644", blob, path, env=env)
        return git("write-tree", env=env).decode().strip()


if __name__ == "__main__":
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    images, check_bob = select_checks(event, os.environ["GITHUB_SHA"])
    output("images", matrix(images))
    output("check_bob", json.dumps(check_bob))
