"""Codoh's coding agents: the programs a chat runs (ABDOH_EPIC_13.md, story 169).

A chat says three things: `agent`, the program that works (claude: Claude Code; codex: Codex;
antigravity: Antigravity's CLI; opencode: OpenCode; custom: one the user added), `account`, whose
plan or key pays (claude, chatgpt, gemini, openrouter, custom), and `model` (custom: which agent).
Every agent has the same methods, and tells the manager what happens with the same events
(agents/claude.py lists them).
"""

from collections.abc import Callable

# The programs, and the account each uses unless the chat says another.
AGENTS = {
    "claude": {"name": "Claude Code", "account": "claude"},
    "codex": {"name": "Codex", "account": "chatgpt"},
    "antigravity": {"name": "Antigravity", "account": "gemini"},
    "opencode": {"name": "OpenCode", "account": "openrouter"},
    "custom": {"name": "Your own agent", "account": "custom"},  # agents/custom.py
}
# Every agent's name, also of ones Codoh had before (an older chat's answers say who wrote them).
NAMES = {**{agent: info["name"] for agent, info in AGENTS.items()}, "chatgpt": "ChatGPT"}
# Whose plan or key pays, as people say it.
ACCOUNTS = {
    "claude": "Claude",
    "chatgpt": "ChatGPT",
    "gemini": "Gemini",
    "openrouter": "OpenRouter",
    "custom": "Your own agents",
}
# ... and its name in abdoh_core.ai.health (the rests Abdoh's Automatic keeps too). Your own
# agents have none: no other chat ever moves to one by itself.
HEALTH = {"claude": "code", "chatgpt": "chatgpt", "gemini": "gemini", "openrouter": "openrouter"}


class Agent:
    """What the manager asks of an agent (agents/claude.py is the model of one).

    `on_event(dict)` gets: ready, session, note, status, text, tool, tool_result, approval, done.
    """

    agent = ""  # its AGENTS name
    on_event: Callable[[dict], None]

    def send(self, text: str) -> None:
        """A message from the user; the reply comes as events, ending with done."""
        raise NotImplementedError

    def interrupt(self) -> None:
        """Stop the reply being worked on (done comes with stopped)."""
        raise NotImplementedError

    def answer(self, request_id: str, allow: bool, data=None, rules=None, note: str = ""):
        """The user's answer to an approval (allow or not, what they filled in)."""
        raise NotImplementedError

    def set_model(self, model: str) -> None:
        raise NotImplementedError

    def set_mode(self, mode: str) -> None:
        raise NotImplementedError

    def set_effort(self, effort: str) -> None:
        raise NotImplementedError

    def close(self) -> None:
        raise NotImplementedError


def agent_for(account: str, model: str = "") -> str:
    """The agent that works with an account's models (claude: Claude Code). OpenRouter's run
    in the agent of their maker (agents/opencode.py)."""
    if account == "openrouter":
        from abdoh_core.ai.agents.opencode import runner_for

        return runner_for(model)
    return next((a for a, info in AGENTS.items() if info["account"] == account), "claude")
