"""What a connector asks through an agent (abdoh_core/ai/agents/forms.py)."""

from abdoh_core.ai.agents import forms

FORM = {
    "message": "Where should it go?",
    "requestedSchema": {
        "type": "object",
        "properties": {
            "region": {"type": "string", "title": "Region", "enum": ["eu", "us"],
                       "enumNames": ["Europe", "America"]},
            "size": {"type": "integer", "description": "In GB"},
            "backup": {"type": "boolean"},
            "tags": {"type": "array", "items": {"enum": ["web", "db"]}},
            "tier": {"oneOf": [{"const": 1, "title": "Free"}, {"const": 2, "title": "Pro"}]},
        },
    },
}  # fmt: skip


def test_a_form_is_a_question_card_and_your_answers_have_its_types():
    asked = forms.ask("Cloud", FORM)["questions"]
    assert [q["question"] for q in asked] == ["Region", "size: In GB", "backup", "tags", "tier"]
    assert [o["label"] for o in asked[0]["options"]] == ["Europe", "America"]
    assert asked[3]["multiSelect"] and asked[1]["options"] == []
    said = {"Region": "Europe", "size: In GB": "20", "backup": "Yes", "tags": "db, web",
            "tier": "Pro"}  # fmt: skip
    got = forms.reply(FORM, True, said)
    assert got["action"] == "accept"
    assert {**got["content"], "tags": sorted(got["content"]["tags"])} == {
        "region": "eu", "size": 20, "backup": True, "tags": ["db", "web"], "tier": 2}  # fmt: skip
    assert forms.reply(FORM, True, {"size: In GB": "many"})["content"] == {"size": "many"}
    assert forms.reply(FORM, False, {}) == {"action": "decline", "content": None}


def test_a_page_to_open_and_a_plain_yes_or_no():
    page = forms.ask("Cloud", {"message": "Sign in", "url": "https://example.com/in"})
    assert page["url"] == "https://example.com/in"
    assert forms.reply({"url": "https://example.com/in"}, True, {}) == {
        "action": "accept", "content": None}  # fmt: skip
    plain = {"message": "Delete it?"}
    [asked] = forms.ask("Cloud", plain)["questions"]
    assert asked["question"] == "Delete it?"
    assert forms.reply(plain, True, {"Delete it?": "Yes"})["action"] == "accept"
    assert forms.reply(plain, True, {"Delete it?": "No"})["action"] == "decline"
    assert forms.ask("", {"requestedSchema": {"properties": {"x": "odd"}}})["questions"]
