"""codoh/gitgraph.py, the History tab's commit graph (ABDOH_EPIC_17.md, story 239)."""

import shutil
import subprocess

import pytest

from codoh.engine import gitgraph, gitops
from tests.test_codoh_gitops import git, make_repo


def c(h, *parents):
    return {"hash": h, "parents": list(parents)}


def lanes_of(commits):
    return [(r["lane"], r["up"], r["down"], r["through"]) for r in gitgraph.lanes(commits)["rows"]]


def test_a_straight_line_stays_in_one_lane_and_colour():
    got = gitgraph.lanes([c("c", "b"), c("b", "a"), c("a")])
    assert [r["lane"] for r in got["rows"]] == [0, 0, 0] and got["width"] == 1
    assert {r["colour"] for r in got["rows"]} == {0}
    assert got["rows"][0]["up"] == [] and got["rows"][2]["down"] == []


def test_a_branch_and_its_merge():
    #  m (merge of x into b), x on a side lane, b and a on the main lane
    rows = lanes_of([c("m", "b", "x"), c("x", "a"), c("b", "a"), c("a")])
    assert rows[0] == (0, [], [[0, 0], [1, 1]], [])  # the merge opens lane 1
    assert rows[1][0] == 1 and rows[1][3] == [[0, 0]]  # x in lane 1, lane 0 passes
    assert rows[2][0] == 0 and rows[2][3] == [[1, 1]]  # b in lane 0, lane 1 passes (waits for a)
    assert rows[3][0] == 0 and sorted(rows[3][1]) == [[0, 0], [1, 1]]  # both come into a


def test_two_merges_an_octopus_a_criss_cross_and_a_second_root():
    two = gitgraph.lanes([c("m2", "m1", "y"), c("y", "a"), c("m1", "a", "x"), c("x", "a"), c("a")])
    assert two["width"] == 3 and two["rows"][-1]["lane"] == 0  # a, a and x wait at once
    octo = gitgraph.lanes([c("o", "a", "b", "c"), c("c", "r"), c("b", "r"), c("a", "r"), c("r")])
    assert len(octo["rows"][0]["down"]) == 3 and octo["width"] == 3
    assert len(octo["rows"][-1]["up"]) == 3  # all three come back to the root
    cross = gitgraph.lanes([c("p", "a", "b"), c("q", "b", "a"), c("a", "r"), c("b", "r"), c("r")])
    assert cross["rows"][-1]["lane"] == 0 and cross["width"] >= 2
    roots = gitgraph.lanes([c("m", "a", "z"), c("z"), c("a")])
    assert roots["rows"][1]["down"] == [] and roots["rows"][2]["down"] == []


def test_refs_become_badges():
    assert gitgraph.parse_refs("HEAD -> main, origin/main, origin/HEAD, tag: v1.0, feature/x") == [
        {"name": "main", "kind": "head"},
        {"name": "origin/main", "kind": "remote"},
        {"name": "v1.0", "kind": "tag"},
        {"name": "feature/x", "kind": "branch"},
    ]


needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git isn't installed")


@pytest.fixture
def repo(tmp_path):
    root = make_repo(tmp_path / "work")
    for n in range(5):
        (root / "f.txt").write_text(f"{n}\n", encoding="utf-8")
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", f"step {n}")
    git(root, "switch", "-q", "-c", "side")
    (root / "side.txt").write_text("side\n", encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "fix: the side")
    git(root, "switch", "-q", "main")
    git(root, "merge", "-q", "--no-ff", "--no-edit", "side")
    git(root, "tag", "v1")
    return root


@needs_git
def test_history_pages_refs_and_search(repo, tmp_path):
    first = gitops.do(repo, tmp_path, "log", {"limit": 3})
    assert first["ok"] and len(first["commits"]) == 3 and first["more"]
    top = first["commits"][0]
    assert top["head"] and len(top["parents"]) == 2
    assert {"name": "main", "kind": "head"} in top["refs"] and {"name": "v1", "kind": "tag"} in top[
        "refs"
    ]
    assert top["graph"]["down"] and first["width"] == 2
    rest = gitops.do(repo, tmp_path, "log", {"skip": 3, "limit": 50})
    assert len(rest["commits"]) == 4 and not rest["more"]
    found = gitops.do(repo, tmp_path, "log", {"search": "THE SIDE"})
    assert [x["subject"] for x in found["commits"]] == ["fix: the side"]
    by_hash = gitops.do(repo, tmp_path, "log", {"search": top["short"]})
    assert by_hash["commits"][0]["hash"] == top["hash"]


@needs_git
def test_codohs_own_checkpoints_stay_out_of_the_history(repo, tmp_path):
    from codoh.engine import checkpoints

    (repo / "f.txt").write_text("edited by the agent\n", encoding="utf-8")
    checkpoints.snapshot(repo, f"{checkpoints.PREFIX}/chat-1/1-after")
    look = checkpoints.snapshot(repo, "")  # Edit from here's look: no ref left behind
    assert look  # a commit to compare with, but no ref
    assert git(repo, "for-each-ref", "--format=%(refname)", "refs/codoh").split() == [
        f"{checkpoints.PREFIX}/chat-1/1-after"
    ]
    shown = gitops.do(repo, tmp_path, "log", {"limit": 50})["commits"]
    assert len(shown) == 7 and not any("checkpoint" in x["subject"] for x in shown)


@needs_git
def test_a_commit_shows_its_files_and_diffs(repo, tmp_path):
    side = gitops.do(repo, tmp_path, "log", {"search": "the side"})["commits"][0]
    got = gitops.do(repo, tmp_path, "show", {"ref": side["short"]})
    assert got["ok"] and got["message"] == "fix: the side"
    assert got["files"] == [{"path": "side.txt", "added": 1, "removed": 0, "state": "added"}]
    diff = gitops.do(repo, tmp_path, "commit_diff", {"ref": side["hash"], "path": "side.txt"})
    assert "+side" in diff["text"]
    root = gitops.do(repo, tmp_path, "log", {"skip": 6})["commits"][0]
    assert gitops.do(repo, tmp_path, "show", {"ref": root["hash"]})["files"][0]["path"] == "f.txt"
    assert not gitops.do(repo, tmp_path, "show", {"ref": "--all"})["ok"]
    assert not gitops.do(repo, tmp_path, "show", {"ref": "deadbeef"})["ok"]


@needs_git
def test_commit_actions(repo, tmp_path):
    step = gitops.do(repo, tmp_path, "log", {"search": "step 3"})["commits"][0]
    assert gitops.do(repo, tmp_path, "branch_at", {"name": "old", "ref": step["hash"]})["ok"]
    assert git(repo, "rev-parse", "old").strip() == step["hash"]
    side = gitops.do(repo, tmp_path, "log", {"search": "the side"})["commits"][0]
    assert gitops.do(repo, tmp_path, "revert", {"ref": side["hash"]})["ok"]
    assert git(repo, "log", "-1", "--format=%s").startswith('Revert "fix: the side"')
    assert not (repo / "side.txt").exists()
    git(repo, "switch", "-q", "-c", "pick", "old")
    assert gitops.do(repo, tmp_path, "cherry_pick", {"ref": side["hash"]})["ok"]
    assert (repo / "side.txt").exists()
    git(repo, "switch", "-q", "main")
    assert gitops.do(repo, tmp_path, "merge", {"name": "pick"})["ok"]
    assert gitops.do(repo, tmp_path, "checkout_commit", {"ref": step["hash"]})["detached"]
    assert gitops.do(repo, tmp_path, "status")["detached"]


@needs_git
def test_an_empty_repository_has_no_history(tmp_path):
    root = make_repo(tmp_path / "empty")
    got = gitops.do(root, tmp_path, "log")
    assert got == {"ok": True, "commits": [], "width": 0, "more": False, "head": ""}
    subprocess.run(["git", "-C", str(root), "status"], check=True, capture_output=True)
