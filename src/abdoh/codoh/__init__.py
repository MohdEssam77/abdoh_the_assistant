"""Codoh: Abdoh's coding assistant page (ABDOH_EPIC_9.md, section 3.1).

A chat about the code in one folder, run by coding agents (codoh/agents) on the user's plans
and keys. Nothing of Abdoh's (its prompt, actions, memory,
conversations) goes to the coding models, and nothing of Codoh's goes to Abdoh.
"""

# How Codoh may act, the same words for every agent (each maps them).
MODES = ("ask", "auto_edit", "plan", "full")
DEFAULT_MODE = "ask"
EFFORTS = ("low", "medium", "high", "xhigh", "max")
