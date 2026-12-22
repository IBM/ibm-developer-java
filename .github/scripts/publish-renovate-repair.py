"""Publish a draft for human review, using the failed update as its parent."""

import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlencode

from renovate_repair import REPOSITORY, api, candidate_tree, git, load_update


def publish(candidate):
    run, pr, paths = load_update()
    number, head = pr["number"], run["head_sha"]
    tree = candidate_tree(head, paths, candidate.read_bytes())
    if tree != os.environ["TESTED_TREE"]:
        raise ValueError("The candidate differs from the tested tree.")
    branch = f"bob/renovate-{number}"
    repo_api = f"repos/{REPOSITORY}"
    owner = REPOSITORY.split("/")[0]
    query = urlencode({"head": f"{owner}:{branch}", "base": "main", "state": "all"})
    previous = api(f"{repo_api}/pulls?{query}")
    if previous:
        print(f"A repair PR already exists for this PR: {previous[0]['html_url']}")
        return

    # Recover a branch created by an earlier attempt only if it represents this exact candidate.
    remote = f"https://github.com/{REPOSITORY}.git"
    ref = f"refs/heads/{branch}"
    existing = git("ls-remote", "--refs", remote, ref).split()
    if existing:
        commit = api(f"{repo_api}/git/commits/{existing[0].decode()}")
        if commit["tree"]["sha"] != tree or [p["sha"] for p in commit["parents"]] != [head]:
            raise ValueError("The existing repair branch has other work. It requires maintainer review.")
    else:
        author = "github-actions[bot]"
        email = "41898282+github-actions[bot]@users.noreply.github.com"
        identity = {f"GIT_{role}_{key}": value for role in ("AUTHOR", "COMMITTER")
                    for key, value in (("NAME", author), ("EMAIL", email))}
        message = f"Propose UBI runtime repair for #{number}\n\nSigned-off-by: {author} <{email}>\n"
        commit = git("commit-tree", tree, "-p", head, input=message.encode(),
                     env={**os.environ, **identity}).decode().strip()
        # An empty expected value creates the branch only if the remote ref is still absent.
        git("-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential",
            "push", f"--force-with-lease={ref}:", remote, f"{commit}:{ref}")

    checks = f"https://github.com/{REPOSITORY}/actions/runs"
    body = (f"IBM Bob proposed this fix for #{number} at `{head}`. "
            "This draft includes the original Renovate update and one repair.\n\n"
            f"[Failed run]({checks}/{run['id']}) · [Diagnosis and passing image tests]({checks}/{os.environ['GITHUB_RUN_ID']})\n\n"
            "Approve pending workflow runs if prompted. Review the Dockerfiles, Runtime gate and DCO before marking this ready.")
    payload = {"base": "main", "head": branch, "draft": True, "body": body,
               "title": f"Proposed repair for UBI rebuild #{number}"}
    result = subprocess.check_output(["gh", "api", "--method", "POST", f"{repo_api}/pulls",
                                      "--input", "-"], input=json.dumps(payload).encode())
    print(json.loads(result)["html_url"])


if __name__ == "__main__":
    publish(Path(sys.argv[1]))
