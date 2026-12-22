"""Skills: each agent's places, the SKILL.md template and the panel (story 308)."""

from __future__ import annotations

from pathlib import Path

import pytest

from codoh.engine import skills
from tests.codoh._helpers import codoh_world  # noqa: F401


@pytest.mark.parametrize(("agent", "project", "user"), [
    ("claude", ".claude/skills", ".claude/skills"),
    ("codex", ".codex/skills", ".codex/skills"),
    ("antigravity", ".agents/skills", ".gemini/config/skills"),
])  # fmt: skip
def test_each_agent_has_its_own_folders(tmp_path, agent, project, user):
    home, repo = tmp_path / "home", tmp_path / "repo"
    found = skills.places(agent, repo, home)
    assert [(p["scope"], Path(p["path"])) for p in found] == [
        ("project", repo / project), ("user", home / user)]  # fmt: skip
    made = skills.add(agent, "user", repo, "review-api", "Use when: an API changes", home)
    assert made == home / user / "review-api" / "SKILL.md"
    text = made.read_text(encoding="utf-8")
    assert text.startswith('---\nname: review-api\ndescription: "Use when: an API changes"\n---')
    assert skills.listed(agent, repo, home) == [{"name": "review-api", "scope": "user",
                                                 "about": "Use when: an API changes",
                                                 "path": str(made)}]  # fmt: skip
    assert skills.places("nobody", repo, home) == []


def test_bad_names_are_refused_and_nothing_is_overwritten(tmp_path):
    for bad in ("review api", "a/b", "..", "-x", "x-", "Ünï", "", "a" * 65):
        with pytest.raises(skills.SkillError):
            skills.add("claude", "project", tmp_path, bad, "Use when...", tmp_path / "home")
    assert skills.add("claude", "project", tmp_path, "Ship-It", "Use when shipping",
                      tmp_path).name == "SKILL.md"  # fmt: skip
    path = tmp_path / ".claude" / "skills" / "ship-it" / "SKILL.md"
    path.write_text("mine", encoding="utf-8")
    with pytest.raises(skills.SkillError, match="already"):
        skills.add("claude", "project", tmp_path, "ship-it", "Use when shipping", tmp_path)
    assert path.read_text(encoding="utf-8") == "mine"
    with pytest.raises(skills.SkillError, match="when"):
        skills.add("claude", "project", tmp_path, "other", "  ", tmp_path)


def test_a_folded_description_is_read():
    text = "---\nname: x\ndescription: >-\n  Use this skill when\n  it rains.\n---\n# X"
    assert skills._front(text) == {"name": "x", "description": "Use this skill when it rains."}


def test_the_panel_lists_and_adds_and_the_agent_picks_it_up(world, tmp_path):
    world.codoh.home = tmp_path / "home"
    cid = world.new_chat()
    assert world.codoh.send(cid, "hi")["ok"]
    eng = world.engines[-1]
    eng.on_event({"type": "commands", "commands": [{"name": "init", "group": "Built in"}]})
    eng.on_event({"type": "done", "ok": True})
    view = world.codoh.skills(cid)
    assert view["agent"] == "claude" and view["files"] == []
    assert [p["scope"] for p in view["places"]] == ["project", "user"]
    assert view["commands"]["items"] == [{"name": "init", "group": "Built in"}]
    added = world.codoh.add_skill(cid, "deploy", "Use when deploying", "project")
    assert added["ok"] and Path(added["path"]) == world.project / ".claude/skills/deploy/SKILL.md"
    assert eng.closed  # it starts afresh, with the new skill, at the next message
    assert world.codoh.skills(cid)["files"][0]["name"] == "deploy"
    assert not world.codoh.add_skill(cid, "deploy", "Again", "project")["ok"]
    assert not world.codoh.add_skill(cid, "bad name", "Use when", "project")["ok"]
