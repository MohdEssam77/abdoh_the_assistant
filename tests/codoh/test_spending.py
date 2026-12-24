"""What the tokens are worth (codoh/engine/spending.py, prices.py): the agents' logs summed up."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from codoh.config import CodohConfig, load_config, save_config
from codoh.engine import prices, spending
from tests.codoh._helpers import World, codoh_world  # noqa: F401

NOW = datetime(2026, 12, 24, 15, 30).timestamp()
LIST = {"data": [
    {"id": "anthropic/claude-opus-5.6", "pricing": {
        "prompt": "0.000004", "completion": "0.00002", "input_cache_read": "0.0000002",
        "input_cache_write": "0.000005", "input_cache_write_1h": "0.000008", "web_search": "0.01"}},
    {"id": "anthropic/claude-opus-5.6:batch", "pricing": {"prompt": "1", "completion": "1"}},
    {"id": "openai/gpt-6.2-sol", "pricing": {
        "prompt": "0.000002", "completion": "0.00001", "input_cache_read": "0.0000002",
        "overrides": [{"min_prompt_tokens": 272000, "prompt": "0.000004"}]}},
    {"id": "google/gemini-4-neon", "pricing": {"prompt": "0.000001", "completion": "0.000005"}},
    {"id": "qwen/qwen4-coder", "pricing": {"prompt": "0.0000003", "completion": "0.0000012"}},
    {"id": "openrouter/auto", "pricing": {"prompt": "-1", "completion": "-1"}},
]}  # fmt: skip


def iso(hours_ago: float) -> str:
    return datetime.fromtimestamp(NOW - hours_ago * 3600, UTC).isoformat().replace("+00:00", "Z")


def claude_line(name, ago=1.0, model="claude-opus-5-6", cwd="C:/work/site", **usage) -> str:
    usage = {"input_tokens": 1000, "output_tokens": 100, **usage}
    return json.dumps({"type": "assistant", "timestamp": iso(ago), "requestId": f"req_{name}",
                       "cwd": cwd, "message": {"id": f"msg_{name}", "model": model,
                                               "usage": usage}}) + "\n"  # fmt: skip


def codex_line(total, last, ago=1.0) -> str:
    def usage(given, cached, output):
        return {"input_tokens": given, "cached_input_tokens": cached, "output_tokens": output}

    return json.dumps({"timestamp": iso(ago), "type": "event_msg", "payload": {
        "type": "token_count", "info": {"total_token_usage": usage(*total),
                                        "last_token_usage": usage(*last)}}}) + "\n"  # fmt: skip


@pytest.fixture
def desk(tmp_path):
    home = tmp_path / "home"
    logs = home / ".claude" / "projects" / "site"
    logs.mkdir(parents=True)
    clock = SimpleNamespace(now=NOW)

    def make():
        return spending.Spending(
            tmp_path / "spending",
            home=lambda: home,
            codex_home=tmp_path / "codex-openrouter",
            prices=prices.Prices(
                tmp_path / "spending" / "prices.json", fetch=lambda: LIST, now=lambda: clock.now
            ),
            now=lambda: clock.now,
        )

    def read(one):
        clock.now += spending.LOOK_SECONDS
        one.look(wait=True)
        return one.report()

    return SimpleNamespace(home=home, logs=logs, make=make, read=read, clock=clock, tmp=tmp_path)


def put(path, *lines, mode="a"):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open(mode, encoding="utf-8", newline="\n") as f:
        f.writelines(lines)
    os.utime(path, (NOW, NOW))


def plan(report, account, span="day"):
    return next((p for p in report[span]["plans"] if p["account"] == account), None)


def test_a_claude_reply_is_worth_what_its_tokens_cost(desk):
    put(desk.logs / "a.jsonl", claude_line(
        "1", input_tokens=1000, output_tokens=2000, cache_read_input_tokens=50_000,
        cache_creation_input_tokens=3000, cache_creation={"ephemeral_1h_input_tokens": 1000},
        server_tool_use={"web_search_requests": 2}))  # fmt: skip
    got = plan(desk.read(desk.make()), "claude")
    wanted = 1000 * 4e-6 + 2000 * 2e-5 + 50_000 * 2e-7 + 2000 * 5e-6 + 1000 * 8e-6 + 0.02
    assert got["usd"] == pytest.approx(wanted)
    assert got["tokens"] == 56_000 and got["replies"] == 1
    assert got["models"][0]["cached"] == 50_000 and got["models"][0]["written"] == 3000


def test_each_reply_counts_once(desk):
    """Claude Code writes a reply once per part of it, and a copied chat has it again."""
    put(desk.logs / "a.jsonl", claude_line("1"), claude_line("1"), claude_line("2"))
    put(desk.logs / "copy.jsonl", claude_line("1"), claude_line("2"), claude_line("3"))
    assert plan(desk.read(desk.make()), "claude")["replies"] == 3


def test_only_new_lines_are_read_also_after_a_restart(desk, monkeypatch):
    put(desk.logs / "a.jsonl", claude_line("1"))
    one = desk.make()
    desk.read(one)
    lines = []
    real = spending.Spending._claude

    def noted(self, line, *rest):
        lines.append(line)
        real(self, line, *rest)

    monkeypatch.setattr(spending.Spending, "_claude", noted)
    put(desk.logs / "a.jsonl", claude_line("2"))
    assert plan(desk.read(one), "claude")["replies"] == 2
    again = desk.make()
    put(desk.logs / "a.jsonl", claude_line("3"))
    assert plan(desk.read(again), "claude")["replies"] == 3
    assert len(lines) == 2


def test_a_line_still_being_written_is_read_the_next_time(desk):
    whole = claude_line("1")
    put(desk.logs / "a.jsonl", whole[:40])
    one = desk.make()
    assert plan(desk.read(one), "claude") is None
    put(desk.logs / "a.jsonl", whole[40:])
    assert plan(desk.read(one), "claude")["replies"] == 1


def test_a_deleted_or_rewritten_log_changes_nothing(desk):
    """Claude Code deletes its logs after a month."""
    put(desk.logs / "a.jsonl", claude_line("1"), claude_line("2"))
    one = desk.make()
    desk.read(one)
    put(desk.logs / "a.jsonl", claude_line("1"), mode="w")
    assert plan(desk.read(one), "claude")["replies"] == 2
    (desk.logs / "a.jsonl").unlink()
    assert plan(desk.read(desk.make()), "claude")["replies"] == 2


def test_the_three_spans(desk):
    ages = {"now": 0.1, "day": 22, "week": 24 * 4, "month": 24 * 20, "old": 24 * 45}
    put(desk.logs / "a.jsonl", *(claude_line(name, ago) for name, ago in ages.items()))
    got = desk.read(desk.make())
    assert [plan(got, "claude", s)["replies"] for s in ("day", "week", "month")] == [2, 3, 4]
    assert [len(got[s]["bars"]) for s in ("day", "week", "month")] == [24, 7, 30]
    for span in ("day", "week", "month"):  # the bars add up to the plans
        bars = sum(b["by"].get("claude", {}).get("usd", 0) for b in got[span]["bars"])
        assert bars == pytest.approx(plan(got, "claude", span)["usd"])
    assert got["day"]["bars"][-1]["by"] and got["month"]["bars"][-1]["at"] == "2026-12-24"


def test_the_days_you_pick(desk):
    ages = {"now": 0.1, "week": 24 * 4, "month": 24 * 20, "old": 24 * 100, "gone": 24 * 400}
    put(desk.logs / "a.jsonl", *(claude_line(name, ago) for name, ago in ages.items()))
    one = desk.make()
    assert "custom" not in desk.read(one)

    def custom(start, end):
        got = one.report(start=start, end=end)
        assert got["since"] == "2026-09-15"
        return got["custom"]

    today = datetime.fromtimestamp(NOW).date()

    def ago(days):
        return (today - timedelta(days=days)).isoformat()

    def replies(got):
        return sum(p["replies"] for p in got["plans"])

    week = custom(ago(6), ago(0))
    assert (week["unit"], len(week["bars"]), replies(week)) == ("day", 7, 2)
    assert week["bars"] == one.report()["week"]["bars"]
    hours = custom(ago(4), ago(4))
    assert (hours["unit"], len(hours["bars"]), replies(hours)) == ("hour", 24, 1)
    assert sum(1 for b in hours["bars"] if b["by"]) == 1
    between = custom(ago(19), ago(5))  # neither end's neighbour is in it
    assert replies(between) == 0 and between["plans"] == []
    weeks = custom(ago(120), ago(3))
    assert (weeks["unit"], len(weeks["bars"]), replies(weeks)) == ("week", 17, 3)
    assert sum(b["by"].get("claude", {}).get("tokens", 0) for b in weeks["bars"]) == sum(
        p["tokens"] for p in weeks["plans"]
    )
    turned = custom(ago(0), ago(6))  # the wrong way round, as it was asked
    assert turned["asked"] == [ago(0), ago(6)] and turned["bars"] == week["bars"]
    far = custom("2001-01-01", "2090-01-01")  # only what is kept, up to today
    assert far["last"] == today.isoformat() and replies(far) == 4 and len(far["bars"]) == 53
    for start, end in (("", ago(0)), ("soon", ago(0)), (None, None), ("2026-02-30", ago(0))):
        assert "custom" not in one.report(start=start, end=end)


def test_codex_counts_a_message_once_with_the_cached_part_cheaper(desk):
    log = desk.home / ".codex" / "sessions" / "2026" / "12" / "24" / "rollout-1.jsonl"
    meta = json.dumps(
        {"timestamp": iso(2), "type": "session_meta", "payload": {"cwd": "C:/work/app"}}
    )
    turn = json.dumps({"timestamp": iso(2), "type": "turn_context",
                       "payload": {"cwd": "C:/work/app", "model": "gpt-6.2-sol"}})  # fmt: skip
    first = codex_line((10_000, 4000, 500), (10_000, 4000, 500))
    second = codex_line((300_000, 4000, 600), (290_000, 0, 100))  # a long one: dearer
    nothing = json.dumps({"timestamp": iso(1), "type": "event_msg",
                          "payload": {"type": "token_count", "info": None}})  # fmt: skip
    put(log, meta + "\n", turn + "\n", nothing + "\n", first, first, second)
    put(log.with_name("rollout-fork.jsonl"), meta + "\n", turn + "\n", first, second)
    got = plan(desk.read(desk.make()), "chatgpt")
    assert got["replies"] == 2
    short = 6000 * 2e-6 + 4000 * 2e-7 + 500 * 1e-5
    assert got["usd"] == pytest.approx(short + 290_000 * 4e-6 + 100 * 1e-5)
    assert got["models"][0]["model"] == "gpt-6.2-sol"


def test_openrouter_is_its_own_plan_whichever_agent_ran_it(desk):
    put(desk.logs / "a.jsonl", claude_line("1", model="anthropic/claude-opus-5.6"))
    log = desk.tmp / "codex-openrouter" / "sessions" / "r.jsonl"
    put(log, codex_line((1000, 0, 10), (1000, 0, 10)))
    one = desk.make()
    one.add("openrouter", "qwen/qwen4-coder", "C:/work/site",
            {"input": 1000, "cached": 0, "written": 0, "output": 10}, usd=0.5)  # fmt: skip
    got = desk.read(one)
    assert [p["account"] for p in got["day"]["plans"]] == ["openrouter"]
    paid = plan(got, "openrouter")
    assert paid["replies"] == 3
    assert next(m for m in paid["models"] if "qwen" in m["model"])["usd"] == 0.5  # what it said


def test_a_model_without_a_price_says_so(desk):
    put(desk.logs / "a.jsonl", claude_line("1", model="claude-nova-9"))
    got = plan(desk.read(desk.make()), "claude")
    assert got["usd"] == 0 and got["tokens"] == 1100 and got["models"][0]["known"] is False


def test_broken_lines_and_a_broken_index_are_no_problem(desk):
    put(desk.logs / "a.jsonl", '{"type":"assistant","usage": broken\n', claude_line("1"),
        '{"type":"assistant","message":{"usage":7,"model":"x"}}\n',
        '["assistant","usage"]\n')  # fmt: skip
    assert plan(desk.read(desk.make()), "claude")["replies"] == 1
    for words in ("{", "[]", '{"version": 1}', '{"version": 1, "rows": 5, "files": 1, "seen": 2}'):
        (desk.tmp / "spending" / "index.json").write_text(words, encoding="utf-8")
        assert plan(desk.read(desk.make()), "claude")["replies"] == 1, words


@pytest.mark.parametrize("model", ["claude-opus-5-6", "claude-opus-5-6-20261221",
                                   "anthropic/claude-opus-5.6", "claude-opus-5-6[1m]",
                                   "Claude Opus 5.6"])  # fmt: skip
def test_a_model_is_found_however_it_is_written(model, tmp_path):
    p = prices.Prices(tmp_path / "p.json", fetch=lambda: LIST, now=lambda: NOW)
    p.renew()
    assert p.of(model)["prompt"] == 4e-6
    assert p.of("gemini-4-neon-high")["prompt"] == 1e-6  # Antigravity: each effort is a model
    assert p.of("openrouter/auto") is None and p.of("") is None


def test_prices_are_asked_once_a_day_and_kept(tmp_path):
    asked = []
    clock = SimpleNamespace(now=NOW)

    def fetch():
        asked.append(1)
        if len(asked) == 2:
            raise OSError("no network")
        return LIST

    def make():
        return prices.Prices(tmp_path / "p.json", fetch=fetch, now=lambda: clock.now)

    one = make()
    one.renew()
    one.renew()
    make().renew()
    assert len(asked) == 1
    clock.now += prices.FRESH_SECONDS + 1
    old = make()
    old.renew()  # no network: yesterday's prices stay, and it isn't asked at once again
    old.renew()
    assert len(asked) == 2 and old.of("claude-opus-5-6")


@pytest.mark.parametrize("said, wanted", [
    ({"inputTokens": 12437, "outputTokens": 1887, "thoughtTokens": 1885, "cachedReadTokens": 0,
      "totalTokens": 14324}, (12437, 0, 0, 1887)),  # Antigravity, as it really says it
    ({"inputTokens": 10_000, "cachedReadTokens": 8000, "cachedWriteTokens": 500,
      "outputTokens": 100, "totalTokens": 10_100}, (1500, 8000, 500, 100)),
    ({"inputTokens": 1500, "cachedReadTokens": 8000, "cachedWriteTokens": 500,
      "outputTokens": 100, "totalTokens": 10_100}, (1500, 8000, 500, 100)),  # without the cached
    ({"inputTokens": 1500, "cachedReadTokens": 8000, "outputTokens": 100, "thoughtTokens": 40,
      "totalTokens": 9640}, (1500, 8000, 0, 140)),
    ({"inputTokens": 7, "outputTokens": 3}, (7, 0, 0, 3)),
])  # fmt: skip
def test_an_acp_agents_tokens(said, wanted):
    got = spending.of_acp(said)
    assert (got["input"], got["cached"], got["written"], got["output"]) == wanted
    assert spending.of_acp({}) is None and spending.of_acp({"inputTokens": 0}) is None


def test_what_you_pay_a_month_is_kept(tmp_path):
    cfg = CodohConfig(app_dir=tmp_path)
    save_config(cfg, {"plan_prices": {"claude": 100, "gemini": 0, "chatgpt": "x"}})
    assert load_config(tmp_path).plan_prices == {"claude": 100.0}
    save_config(cfg, {"plan_prices": "broken"})
    assert load_config(tmp_path).plan_prices == {}


# ----- in Codoh: who tells it, and what the page gets -----


def told(world, cid, monkeypatch):
    monkeypatch.setattr(world.codoh.spending.prices, "_fetch", lambda: LIST)
    monkeypatch.setattr("abdoh_core.ai.openrouter_api.key_spending", lambda key: {"day": 0.04})
    world.codoh.home = world.tmp_path / "home"  # not this computer's own logs
    world.codoh.spending.look(wait=True)
    return world.codoh.spending_report()


SAID = {"inputTokens": 1000, "outputTokens": 100, "totalTokens": 1100}


def test_a_gemini_reply_is_counted_and_the_page_gets_it(world, monkeypatch):
    world.gemini = True
    cid = world.new_chat()
    world.codoh.configure(cid, {"model": "gemini:gemini-4-neon-high"})
    world.codoh.send(cid, "Hello there")
    world.engines[-1].on_event({"type": "tokens", "usage": SAID, "model": "gemini-4-neon-high"})
    world.engines[-1].on_event({"type": "done", "ok": True})
    page = told(world, cid, monkeypatch)
    (gemini,) = page["month"]["plans"]
    assert (gemini["account"], gemini["replies"]) == ("gemini", 1)
    assert gemini["usd"] == pytest.approx(1000 * 1e-6 + 100 * 5e-6)
    assert page["month"]["projects"][0]["name"] == "project"
    assert page["priced"] and page["ready"] and page["names"]["gemini"] == "Gemini"
    json.dumps(page)  # it goes to the page as it is


def test_an_agent_of_a_step_is_counted_on_its_own_plan(world, monkeypatch):
    world.chatgpt = world.gemini = True
    steps = [{"stage": 1, "models": [m], "role": "review", "mode": "plan", "task": "Look"}
             for m in ("opus", "gemini-4-neon-high")]  # fmt: skip
    world.codoh.plan_with_ai = lambda prompt: json.dumps({"mode": "steps", "steps": steps})
    world.cfg.steps_at_once = True
    cid = world.new_chat()
    world.codoh.send(cid, "Have Opus and Gemini review in parallel.")
    agy = next(e for e in world.engines if e.agent == "antigravity")
    agy.on_event({"type": "tokens", "usage": SAID, "model": ""})
    (gemini,) = told(world, cid, monkeypatch)["day"]["plans"]
    assert gemini["account"] == "gemini" and gemini["models"][0]["model"] == "gemini-4-neon-high"


def test_openrouters_own_count_of_the_key():
    from abdoh_core.ai import openrouter_api

    data = {"usage": 9, "usage_daily": 0.5, "usage_weekly": 2, "usage_monthly": None}
    answer = SimpleNamespace(status_code=200, json=lambda: {"data": data})
    http = SimpleNamespace(get=lambda url, **kw: answer)
    assert openrouter_api.key_spending("k", http) == {"day": 0.5, "week": 2.0}
