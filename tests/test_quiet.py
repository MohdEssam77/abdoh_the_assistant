"""Quiet hours (abdoh_core/quiet.py, ABDOH_EPIC_27.md story 356): the times, the switch, and how
they're changed."""

from datetime import datetime

import pytest

from abdoh.config import load_config
from abdoh.self_settings import changes, find, for_claude, parse, shown, view
from abdoh.settings import SettingsError, save_settings
from abdoh_core.quiet import in_quiet_hours, quiet_range, valid_quiet_hours


def at(hour, minute=0):
    return datetime(2026, 5, 10, hour, minute)


def test_over_midnight_and_in_the_day():
    assert in_quiet_hours(at(23, 30), "23:00-07:30") and in_quiet_hours(at(6, 15), "23:00-07:30")
    assert not in_quiet_hours(at(14), "23:00-07:30") and not in_quiet_hours(
        at(7, 30), "23:00-07:30"
    )
    assert in_quiet_hours(at(9), "09:00-17:00") and not in_quiet_hours(at(17), "09:00-17:00")
    assert not in_quiet_hours(at(12), "") and not in_quiet_hours(at(12), "12:00-12:00")
    assert valid_quiet_hours("") and valid_quiet_hours("22:00-06:00")
    assert not valid_quiet_hours("late") and not valid_quiet_hours("25:00-07:00")
    assert quiet_range(" 9:00 \N{EN DASH} 17:5 ") == "09:00-17:05"
    for wrong in ("", "late", "9-17", "08:00-08:00"):
        with pytest.raises(ValueError):
            quiet_range(wrong)


def test_an_old_file_with_no_times_is_off_with_the_usual_ones(app_dir):
    cfg = load_config(app_dir)
    assert cfg.quiet_hours_on and cfg.quiet_hours == "23:00-07:30"  # as it always was
    path = app_dir / "config.yaml"
    path.write_text('quiet_hours: ""\n', encoding="utf-8")
    cfg = load_config(app_dir)
    assert not cfg.quiet_hours_on and cfg.quiet_hours == "23:00-07:30"
    path.write_text('quiet_hours: "22:00-06:00"\n', encoding="utf-8")
    cfg = load_config(app_dir)
    assert cfg.quiet_hours_on and cfg.quiet_hours == "22:00-06:00"


def test_by_voice_the_times_switch_them_on_and_off_keeps_the_times(app_dir):
    def ask(arg):
        knob, value = parse(arg, load_config(app_dir))
        return shown(knob, value), save_settings(app_dir, changes(knob, value))

    said, cfg = ask("quiet_hours | off")
    assert said == "Quiet hours: off" and not cfg.quiet_hours_on
    assert cfg.quiet_hours == "23:00-07:30"
    said, cfg = ask("quiet_hours | 23:00-8:00")
    assert said == "Quiet hours: 23:00 to 08:00"
    assert cfg.quiet_hours_on and cfg.quiet_hours == "23:00-08:00"
    _, cfg = ask("quiet_hours_on | off")
    assert not cfg.quiet_hours_on and cfg.quiet_hours == "23:00-08:00"
    assert "quiet_hours: Quiet hours: HH:MM-HH:MM" in for_claude(cfg)


def test_the_same_time_twice_isnt_taken(app_dir):
    with pytest.raises(SettingsError, match="two different times"):
        save_settings(app_dir, {"quiet_hours": "08:00-08:00"})


def test_the_phone_gets_one_row_with_the_switch(app_dir):
    rows = [s for part in view(load_config(app_dir)) for s in part["settings"]]
    (row,) = [s for s in rows if s["label"] == "Quiet hours"]
    assert (row["key"], row["kind"], row["on"], row["value"]) == (
        "quiet_hours", "hours", True, "23:00-07:30")  # fmt: skip
    assert find("quiet_hours_on").kind == "bool"
