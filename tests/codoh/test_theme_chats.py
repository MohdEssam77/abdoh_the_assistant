"""Theme chats aren't projects: the Themes folder stays out of the side list and the phone's
(story 290)."""

from __future__ import annotations

from codoh import custom_themes
from codoh.phone import views
from tests.codoh._helpers import World, codoh_world  # noqa: F401


def test_the_themes_folder_is_not_a_project_and_its_chats_are_marked(world: World):
    root = custom_themes.root(world.cfg.app_dir)
    theme_chat = world.codoh.new_chat(str(root))["chat"]["id"]
    project_chat = world.new_chat()
    world.codoh.tag_theme(theme_chat, "custom:mint")

    state = world.codoh.state()
    paths = [f["path"] for f in state["folders"]]
    assert str(world.project) in paths
    assert all(custom_themes.FOLDER not in p.split("\\")[-1:] for p in paths)
    kinds = {c["id"]: c.get("kind") for c in state["chats"]}
    assert kinds[theme_chat] == "theme" and kinds[project_chat] is None

    # the phone's list leaves it out too
    listed = [c["id"] for c in views.chats(state)["chats"]]
    assert project_chat in listed and theme_chat not in listed


def test_a_themes_latest_chat_is_found_by_its_tag_or_its_old_name(world: World):
    root = str(custom_themes.root(world.cfg.app_dir))
    old = world.codoh.new_chat(root)["chat"]["id"]
    world.codoh.rename(old, "Theme: Mint")  # made before chats were tagged
    assert world.codoh.theme_chat("custom:mint", "Mint")["id"] == old

    world.clock.now += 10
    tagged = world.codoh.new_chat(root)["chat"]["id"]
    world.codoh.tag_theme(tagged, "custom:mint")
    assert world.codoh.theme_chat("custom:mint", "Mint")["id"] == tagged
    assert world.codoh.theme_chat("custom:other", "Other") is None

    # a chat named like a theme in a real project isn't the theme's
    project = world.new_chat()
    world.codoh.rename(project, "Theme: Paper")
    assert world.codoh.theme_chat("custom:paper", "Paper") is None
