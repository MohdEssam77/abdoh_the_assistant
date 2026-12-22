from abdoh.cli import main


def test_no_command_prints_help(capsys):
    assert main([]) == 0
    assert "usage: abdoh" in capsys.readouterr().out


def test_browser_check_reads_a_page_and_says_so(tmp_path, monkeypatch, capsys):
    from abdoh.browser import engine
    from abdoh.browser.engine import PageSnapshot

    class Backend:
        reads = []

        def __init__(self, browsers_dir):
            self.closed = False

        def available(self):
            return {"ready": True, "channel": "msedge"}

        def fetch_page(self, profile, url):
            Backend.reads.append(url)
            profile.mkdir(parents=True)
            return PageSnapshot(url=url, title="Abdoh check", text="It works")

        def close(self):
            self.closed = True

    monkeypatch.setenv("ABDOH_HOME", str(tmp_path))
    monkeypatch.setattr("abdoh.cli.setup_logging", lambda *a, **k: None)  # not the real log
    monkeypatch.setattr(engine, "PlaywrightBackend", Backend)
    assert main(["browser-check"]) == 0
    assert "msedge): it works" in capsys.readouterr().out
    assert Backend.reads[0].startswith("data:text/html")
    assert not (tmp_path / "browser" / "profiles" / "check").exists()  # its profile is gone
    monkeypatch.setattr(Backend, "available", lambda self: {"ready": False})
    assert main(["browser-check"]) == 1
