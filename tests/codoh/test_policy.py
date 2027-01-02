"""The rules of a team's computer, and how commits are written (codoh/engine/policy.py)."""

import json
import subprocess

import pytest

from codoh.engine import policy
from codoh.mods import Mods
from tests.codoh._helpers import codoh_world  # noqa: F401


@pytest.fixture(autouse=True)
def nobody_elses_rules(monkeypatch, tmp_path):
    monkeypatch.setattr(policy, "_registry", dict)
    monkeypatch.setattr(policy, "system_file", lambda: tmp_path / "none" / "policy.json")


def rule(app_dir, **rules):
    app_dir.mkdir(parents=True, exist_ok=True)
    (app_dir / "policy.json").write_text(json.dumps(rules), encoding="utf-8")


def test_a_later_place_wins(tmp_path):
    rule(tmp_path, organization="Mine", disallow_cloud=True)
    system = tmp_path / "system.json"
    system.write_text('{"organization": "Acme", "disallow_mods": "1"}', encoding="utf-16")
    found = policy.load_policy(tmp_path, system_path=system,
                               registry=lambda: {"disallow_cloud": 0, "disallow_mods": "0",
                                                 "disallow_full_access": 1})  # fmt: skip
    assert found["organization"] == "Acme" and len(found["sources"]) == 3
    assert found["disallow_full_access"] is True
    assert found["disallow_cloud"] is False and found["disallow_mods"] is False


def test_a_file_that_cant_be_read_forbids_everything(tmp_path):
    (tmp_path / "policy.json").write_text('{"disallow_cloud": true,,}', encoding="utf-8")
    found = policy.load_policy(tmp_path)
    assert all(found[key] for key in policy.LOCKS) and found["problems"]


def test_no_rules_no_change(world):  # noqa: F811
    assert world.codoh.state()["forbidden"] == []
    cid = world.codoh.new_chat(str(world.project), mode="full")["chat"]["id"]
    assert world.codoh.chat(cid)["chat"]["mode"] == "full"


def test_full_access_is_off_everywhere(world):  # noqa: F811
    codoh = world.codoh
    old = codoh.new_chat(str(world.project), mode="full")["chat"]["id"]
    rule(codoh.cfg.app_dir, organization="Acme", disallow_full_access=True)
    assert codoh.state()["forbidden"] == ["full"]
    cid = codoh.new_chat(str(world.project), mode="full")["chat"]["id"]
    assert codoh.chat(cid)["chat"]["mode"] == "auto_edit"
    res = codoh.configure(cid, {"mode": "full"})
    assert not res["ok"] and "Acme" in res["error"]
    codoh.send(old, "Go")  # it had full access before the rule came
    assert (
        codoh.chat(old)["chat"]["mode"] == "auto_edit"
        and world.engines[-1].settings["mode"] == "auto_edit"
    )
    assert codoh._mode_allows("full", "Bash") is False and codoh._mode_allows("full", "Edit")


def test_the_cloud_the_terminal_and_settings(world):  # noqa: F811
    codoh = world.codoh
    codoh.cfg.phone_terminal = True
    assert policy.phone_terminal(codoh.cfg)
    rule(codoh.cfg.app_dir, disallow_cloud=True, disallow_phone_terminal=True,
         disallow_full_access=True)  # fmt: skip
    assert not policy.phone_terminal(codoh.cfg)
    assert "cloud is off" in codoh.cloud_why_not("claude", "claude", world.project)
    for patch in ({"default_mode": "full"}, {"run_where": "auto"}, {"phone_terminal": True}):
        assert not codoh.change_settings(patch)["ok"]
    assert codoh.change_settings({"default_mode": "plan"})["ok"]


def test_mods_are_off(tmp_path):
    folder = tmp_path / "mods" / "big"
    folder.mkdir(parents=True)
    (folder / "mod.json").write_text('{"name": "Big"}', encoding="utf-8")
    (folder / "mod.css").write_text("b{}", encoding="utf-8")
    assert Mods(tmp_path).all()[0]["on"]
    rule(tmp_path, disallow_mods=True)
    mods = Mods(tmp_path)
    assert not mods.all()[0]["on"] and not mods.set_on("big", True)
    assert not mods.customize(None, "make it blue")["ok"]


# ----- commits -----


def test_only_your_own_choice_is_kept(tmp_path):
    rule(tmp_path, force_strip_co_author=True, commit_convention="conventional")
    saved = policy.save_conventions(tmp_path, {"commit_convention": "odd"})
    assert saved["conventions"] == {"strip_co_author": True, "commit_convention": "conventional"}
    (tmp_path / "policy.json").unlink()
    assert policy.conventions(tmp_path) == {"strip_co_author": False, "commit_convention": "none"}


@pytest.mark.parametrize(("line", "fine"), [
    ("feat: add it", True), ("fix(ui)!: wrap", True), ("Merge branch 'a'", True),
    ('Revert "feat: x"', True), ("updated stuff", False), ("feat add", False),
    ("feature: x", False),
])  # fmt: skip
def test_conventional(line, fine):
    assert (policy.style_why_not(f"{line}\n\nmore", "conventional") == "") is fine
    assert policy.style_why_not(line, "none") == ""


def test_a_commit_made_in_codoh(world):  # noqa: F811
    codoh, repo = world.codoh, str(world.project)
    for args in (["init", "-q"], ["config", "user.name", "T"], ["config", "user.email", "t@t"]):
        subprocess.run(["git", "-C", repo, *args], check=True)
    (world.project / "new.txt").write_text("x", encoding="utf-8")
    how = {"strip_co_author": True, "commit_convention": "conventional"}
    policy.save_conventions(codoh.cfg.app_dir, how)
    res = codoh.git_op(repo, "", "commit", {"message": "stuff", "all": True})
    assert not res["ok"] and "feat:" in res["error"]
    message = "feat: new\n\nCo-Authored-By: Bot <b@b>"
    assert codoh.git_op(repo, "", "commit", {"message": message, "all": True})["ok"]
    log = subprocess.run(["git", "-C", repo, "log", "-1", "--format=%B"], capture_output=True)
    assert log.stdout.decode().strip() == "feat: new"


def test_claude_codes_own_commits(tmp_path):
    from abdoh_core.ai.agents.claude import ClaudeChat

    chat = ClaudeChat("claude.exe", tmp_path, lambda event: None)
    assert "--settings" not in chat.command()
    chat.unsigned = True
    at = chat.command().index("--settings")
    assert json.loads(chat.command()[at + 1]) == {"attribution": {"commit": "", "pr": ""}}
