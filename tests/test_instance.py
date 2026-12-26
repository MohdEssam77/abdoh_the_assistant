import queue
import socket
import threading

from abdoh.instance import InstanceLock, ask_running_instance_to_show
from abdoh_core import instance as core


def test_second_instance_is_refused_and_can_show_first(tmp_path):
    first = InstanceLock(tmp_path)
    assert first.acquire()
    shown = threading.Event()
    first.serve(on_show=shown.set)
    try:
        second = InstanceLock(tmp_path)
        assert not second.acquire()
        assert ask_running_instance_to_show(tmp_path)
        assert shown.wait(2)
    finally:
        first.release()
    third = InstanceLock(tmp_path)
    assert third.acquire()
    third.release()


def test_a_second_start_can_hand_over_a_folder(tmp_path):
    first = InstanceLock(tmp_path)
    assert first.acquire()
    came = queue.Queue()
    first.serve(lambda: came.put("show"), came.put)
    folder = tmp_path / ("Räume " + "x" * 120)
    folder.mkdir()
    try:
        for words in (str(tmp_path / "gone"), str(folder)):
            assert core.ask_running_instance_to_show(tmp_path, "abdoh", folder=words)
        assert came.get(timeout=2) == str(folder)  # the one that isn't there was dropped
        port = int((tmp_path / "abdoh.port").read_text())
        for junk in (b"open", b"run calc.exe", b"\xff\xfe", b""):
            with socket.create_connection(("127.0.0.1", port), timeout=2) as s:
                s.sendall(junk)
        assert core.ask_running_instance_to_show(tmp_path, "abdoh")
        assert came.get(timeout=2) == "show" and came.empty()
    finally:
        first.release()


def test_show_without_running_instance(tmp_path):
    assert ask_running_instance_to_show(tmp_path) is False
