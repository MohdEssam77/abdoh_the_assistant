"""Google Contacts (abdoh/google/contacts.py): names to addresses in mail and invitations."""

import pytest
from test_calendar import EVENTS, Google, account, calendar_router, event, google_client  # noqa: F401
from test_chatgpt import Response, scramble
from test_gmail import mail_router, said

from abdoh.claude.brain import system_prompt
from abdoh.config import Config
from abdoh.google.auth import CONTACTS_SCOPE, EVENTS_SCOPE, Account, GoogleError, Session, missing
from abdoh.google.contacts import URL, Contacts, WhoError, with_addresses


def person(name, *emails, nickname=""):
    return {"names": [{"displayName": name}], "emailAddresses": [{"value": e} for e in emails],
            "nicknames": [{"value": nickname}] if nickname else []}  # fmt: skip


PEOPLE = [person("Sam Lee", "sam@example.org"), person("Anna Berg", "anna@example.org"),
          person("Anna Fox", "fox@example.org"), person("Usman Khan", "usman@example.org"),
          person("José Müller", "jose@example.org", nickname="Pepe"),
          person("No Address")]  # fmt: skip


def contacts_at(tmp_path, people=PEOPLE, **kw):
    google = Google()
    google.answer(URL, Response(200, {"connections": people}))
    return Contacts(Session(account(tmp_path), http=google), **kw), google


def test_a_name_finds_its_person_and_asks_google_once(tmp_path):
    contacts, google = contacts_at(tmp_path)
    for name, who in (("sam", "sam"), ("Berg", "anna"), ("jose muller", "jose"), ("Pepe", "jose")):
        assert contacts.who(name)["email"] == f"{who}@example.org"
    assert len(google.sent) == 1


def test_several_or_nobody_is_a_question_never_a_guess(tmp_path):
    contacts, _ = contacts_at(tmp_path)
    with pytest.raises(WhoError, match=r"called Anna: Anna Berg or Anna Fox\. Which one"):
        contacts.who("Anna")
    with pytest.raises(WhoError, match=r"Did you mean Usman Khan\?"):
        contacts.who("Osman")
    for name in ("Zlatan", "No Address", "!"):
        with pytest.raises(WhoError, match="couldn't find an email address"):
            contacts.who(name)


def test_the_primary_address_every_page_and_a_fresh_look_later(tmp_path):
    now = [0.0]
    contacts, google = contacts_at(tmp_path, clock=lambda: now[0])
    google.answers[URL] = [Response(200, {"connections": PEOPLE, "nextPageToken": "2"}),
                           Response(200, {"connections": [{
                               "names": [{"displayName": "Lea, Dr. <x>"}],
                               "emailAddresses": [{"value": "old@example.org"}, {
                                   "value": "lea@example.org", "metadata": {"primary": True}}],
                           }]}), Response(200, {})]  # fmt: skip
    assert contacts.who("Lea") == {"name": "Lea Dr. x", "names": ["Lea Dr. x"],
                                   "email": "lea@example.org"}  # fmt: skip
    assert google.sent[1][2]["pageToken"] == "2"
    now[0] = 601
    assert contacts.people() == [] and len(google.sent) == 3


def test_google_saying_no_is_said(tmp_path):
    contacts, google = contacts_at(tmp_path)
    google.answers[URL] = [Response(403, {"error": {"message": "People API is disabled"}})]
    with pytest.raises(GoogleError, match="People API is disabled"):
        contacts.who("Sam")


def test_only_names_are_looked_up(tmp_path):
    contacts, google = contacts_at(tmp_path)
    given = '"Lee, Sam" <s@example.org>, bo@example.org'
    assert with_addresses(given, contacts) == (given, False) and google.sent == []
    assert with_addresses("Sam", None) == ("Sam", False)
    assert with_addresses("Sam and bo@example.org", contacts) == (
        "Sam Lee <sam@example.org>, bo@example.org", True)  # fmt: skip


def test_email_sam_asks_first_even_with_send_without_asking(tmp_path):
    router, gmail, _, shown = mail_router(tmp_path, ["ACTION mail: send | Sam | Late | Sorry.\n"],
                                          mail_send_without_asking=True)  # fmt: skip
    router.contacts, _ = contacts_at(tmp_path)
    assert said(router, "email Sam I'm late").startswith("Here's the email to Sam Lee")
    assert gmail.sent == [] and "Sam Lee <sam@example.org>" in shown[-1]
    assert router.handle("yes") == "Sent to Sam Lee."
    assert gmail.sent[0][0] == "Sam Lee <sam@example.org>"


def test_two_annas_send_nothing(tmp_path):
    router, gmail, _, _ = mail_router(tmp_path, ["ACTION mail: send | Anna | Hi | Hello\n"],
                                      ["ACTION mail: forward | m1 | Sam | FYI\n"])  # fmt: skip
    router.contacts, _ = contacts_at(tmp_path)
    assert said(router, "email Anna hello").endswith("Anna Berg or Anna Fox. Which one?")
    assert gmail.sent == []
    assert "email to Sam Lee" in said(router, "forward that to Sam")


def test_inviting_by_name(tmp_path):
    router, google, _, _ = calendar_router(
        tmp_path, ["ACTION calendar: add | Dinner | 2026-12-11 19:00 | 2h | | Sam\n"]
    )
    router.contacts, _ = contacts_at(tmp_path)
    assert said(router, "dinner with Sam on Friday").endswith("and invite sam@example.org?")
    google.answer(EVENTS, Response(200, event()))
    router.handle("yes")
    assert google.sent[-1][3]["attendees"] == [{"email": "sam@example.org"}]


def test_offered_only_with_the_permission(tmp_path):
    cfg = Config(app_dir=tmp_path)
    acc = Account(Account.of(cfg).folder, protect=scramble, unprotect=scramble)
    tokens = {"access_token": "a", "refresh_token": "r", "expires_at": 0}
    acc.save_tokens({**tokens, "scopes": [EVENTS_SCOPE]})  # connected before contacts existed
    assert "Google Contacts" not in system_prompt(cfg)
    assert missing([EVENTS_SCOPE]) == "finding people in your contacts"
    acc.save_tokens({**tokens, "scopes": [EVENTS_SCOPE, CONTACTS_SCOPE]})
    assert "Google Contacts are connected" in system_prompt(cfg)
    assert missing([EVENTS_SCOPE, CONTACTS_SCOPE]) == ""


def test_any_ai_looks_up_addresses_and_is_asked_again_with_them(tmp_path):
    """Claude with its own Gmail connector needs addresses too: it asks Abdoh's contacts, not
    old mail."""
    router, gmail, brain, _ = mail_router(
        tmp_path, ["ACTION contacts: find | Sam, Anna\n"], ["I'll email Sam and Anna Berg."]
    )
    router.contacts, _ = contacts_at(tmp_path)
    assert said(router, "email Sam and Anna") == "I'll email Sam and Anna Berg."
    follow_up = brain.asked[1]
    assert "Sam: Sam Lee <sam@example.org>" in follow_up
    assert "Anna Berg <anna@example.org>" in follow_up and "Anna Fox <fox@example.org>" in follow_up
    assert gmail.sent == []


def test_the_contacts_prompt_is_for_any_ai_once_the_permission_is_given(tmp_path):
    cfg = Config(app_dir=tmp_path)
    acc = Account(Account.of(cfg).folder, protect=scramble, unprotect=scramble)
    tokens = {"access_token": "a", "refresh_token": "r", "expires_at": 0}
    acc.save_tokens({**tokens, "scopes": [CONTACTS_SCOPE]})  # no calendar, no mail in Abdoh
    prompt = system_prompt(cfg)
    assert "ACTION contacts: find" in prompt and "never in old emails" in prompt
