"""undo.py: what was deleted can be put back, each once."""

from abdoh_core.undo import GONE, FileBefore, Undos


def test_each_is_put_back_once():
    undos, back = Undos(), []
    first = undos.keep(lambda: back.append("a"))
    second = undos.keep(lambda: {"name": "b"})
    assert undos.undo(second) == {"ok": True, "name": "b"}
    assert undos.undo(first) == {"ok": True} and back == ["a"]
    assert undos.undo(first) == {"ok": False, "error": GONE}
    assert undos.undo(None) == {"ok": False, "error": GONE}


def test_only_the_last_ones_are_kept():
    undos = Undos(most=2)
    ids = [undos.keep(lambda: None) for _ in range(3)]
    assert [undos.undo(i)["ok"] for i in ids] == [False, True, True]


def test_a_reason_is_said_and_a_crash_is_not():
    def new_one():
        raise ValueError("There's a new one called that.")

    undos = Undos()
    assert undos.undo(undos.keep(new_one))["error"] == "There's a new one called that."
    broken = undos.undo(undos.keep(lambda: 1 / 0))
    assert not broken["ok"] and "division" not in broken["error"]


def test_a_file_comes_back_letter_for_letter_or_not_at_all(tmp_path):
    path = tmp_path / "a.yaml"
    path.write_bytes(b"# mine\r\n- a\r\n- b\r\n")
    file = FileBefore(path)
    path.write_bytes(b"- a\n")
    file.changed()
    assert file.put_back() and path.read_bytes() == b"# mine\r\n- a\r\n- b\r\n"

    file = FileBefore(path)
    path.write_bytes(b"- a\n")
    file.changed()
    path.write_bytes(b"- a\n- c\n")
    assert not file.put_back() and path.read_bytes() == b"- a\n- c\n"


def test_a_file_that_was_not_there_goes_again(tmp_path):
    file = FileBefore(tmp_path / "new.yaml")
    (tmp_path / "new.yaml").write_text("x")
    file.changed()
    assert file.put_back() and not (tmp_path / "new.yaml").exists()
