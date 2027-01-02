"""Projects and chats in your order (ABDOH_EPIC_26.md, story 343): pinned ones on top, and the
projects latest first or as you arranged them. Kept in layout.json (abdoh_core/layout.py):

    "projects": {"zones": {"pinned": [folder, ...], "rest": [folder, ...]},   (rest: your order)
                 "hidden": [folder, ...],   (out of the list, with their chats)
                 "options": {"hidden_card": "always" | "never",   (else: while some are hidden)
                             "hidden_at": "2"}}   (that card's place: after two projects)
    "chats": {"zones": {"pinned": [id, ...]}}

The window sorts its list itself (codoh.js); the phone gets its list sorted from here.
"""

from abdoh_core.layout import LayoutStore, in_zones


def pinned(layout: LayoutStore, place: str) -> list[str]:
    return list(layout.place(place).get("zones", {}).get("pinned", []))


def pin(layout: LayoutStore, place: str, name: str, on: bool = True) -> bool:
    """Pin a project ("projects") or a chat ("chats"), below the ones pinned before; or take it
    off. False: it was so already."""
    now = pinned(layout, place)
    if not name or (name in now) == on:
        return False
    zones = dict(layout.place(place).get("zones", {}))
    zones["pinned"] = [*now, name] if on else [n for n in now if n != name]
    if "rest" in zones:  # your own order: one that's unpinned goes to its top
        rest = [n for n in zones["rest"] if n != name]
        zones["rest"] = rest if on else [name, *rest]
    kept = zones if zones["pinned"] or "rest" in zones else None
    layout.save(place, {**layout.place(place), "zones": kept})
    return True


def hide(layout: LayoutStore, folder: str, on: bool = True) -> bool:
    """A project out of the list, or back in it. False: it was so already."""
    place = layout.place("projects")
    now = place.get("hidden", [])
    if not folder or (folder in now) == on:
        return False
    away = [*now, folder] if on else [n for n in now if n != folder]
    layout.save("projects", {**place, "hidden": away})
    return True


def arrange(layout: LayoutStore, home: dict) -> dict:
    """The phone's home (phone/views.py `chats`) in your order, with what's pinned marked."""
    folders = {f["path"]: f for f in home["folders"]}
    usual = sorted(folders, key=lambda path: not folders[path].get("general"))  # that one first
    zones = in_zones(layout.place("projects").get("zones"), {"pinned": [], "rest": usual})
    for path in zones["pinned"]:
        folders[path]["pinned"] = True
    for path in layout.place("projects").get("hidden", []):
        if path in folders:
            folders[path]["hidden"] = True
    home["folders"] = [folders[p] for p in (*zones["pinned"], *zones["rest"])]
    options = layout.place("projects").get("options", {})  # the card with the hidden ones
    home["hidden_card"] = options.get("hidden_card", "some")
    home["hidden_at"] = options.get("hidden_at", "")
    order = {chat: i for i, chat in enumerate(pinned(layout, "chats"))}
    for chat in home["chats"]:
        if chat["id"] in order:
            chat["pinned"] = True
    home["chats"].sort(key=lambda c: order.get(c["id"], len(order)))  # the rest stays as it is
    return home
