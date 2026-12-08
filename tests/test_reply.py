from abdoh.claude.reply import ACTION_HELP, clean_for_speech, speakable


def run(chunks, allowed=tuple(ACTION_HELP)):
    actions = []
    sentences = list(speakable(chunks, lambda k, a: actions.append((k, a)), allowed))
    return sentences, actions


def test_sentences_are_yielded_as_soon_as_they_end():
    seen = []
    chunks = ["Tokyo is the cap", "ital of Japan. It has ", "about fourteen million people."]
    gen = speakable(iter(chunks), lambda k, a: None)
    for sentence in gen:
        seen.append(sentence)
        if len(seen) == 1:
            assert sentence == "Tokyo is the capital of Japan."
    assert seen == ["Tokyo is the capital of Japan.", "It has about fourteen million people."]


def test_first_sentence_arrives_before_the_rest_of_the_reply():
    def chunks():
        yield "Hello there. "
        raise AssertionError("the first sentence should be yielded before reading more")

    assert next(speakable(chunks(), lambda k, a: None)) == "Hello there."


def test_action_lines_run_and_are_not_spoken():
    sentences, actions = run(
        ["ACTION open_url: https://www.python.org\n", "Opening Python's site."]
    )
    assert actions == [("open_url", "https://www.python.org")]
    assert sentences == ["Opening Python's site."]


def test_claude_can_play_youtube():
    sentences, actions = run(["ACTION play_youtube: lofi hip hop radio\n", "Playing it now."])
    assert actions == [("play_youtube", "lofi hip hop radio")]
    assert sentences == ["Playing it now."]


def test_action_split_across_chunks():
    sentences, actions = run(["ACT", "ION open_app: Spot", "ify\nDone."])
    assert actions == [("open_app", "Spotify")]
    assert sentences == ["Done."]


def test_action_on_the_last_line_without_newline():
    _, actions = run(["Sure.\nACTION open_app: Notepad"])
    assert actions == [("open_app", "Notepad")]


def test_unknown_actions_are_ignored():
    sentences, actions = run(["ACTION run: format c:\nNo."])
    assert actions == []
    assert sentences == ["No."]


def test_allowed_list_is_respected():
    _, actions = run(["ACTION open_url: https://x.y\n"], allowed=("open_app",))
    assert actions == []


def test_words_starting_with_a_is_not_held_back_forever():
    sentences, _ = run(["Actually, ", "yes. Fine."])
    assert sentences == ["Actually, yes.", "Fine."]


def test_numbers_with_dots_are_not_split():
    sentences, _ = run(["Pi is about 3.14 and e is 2.72."])
    assert sentences == ["Pi is about 3.14 and e is 2.72."]


def test_markdown_and_links_are_cleaned():
    sentences, _ = run(["## Answer\n- **Tokyo** is the `capital`. See https://x.y/z for more."])
    assert sentences == ["Answer", "Tokyo is the capital.", "See the link for more."]


def test_clean_for_speech():
    assert clean_for_speech("1. One\n2. Two") == "One Two"
    assert clean_for_speech("Use ```code``` here") == "Use here"


def test_a_broken_or_wrapped_action_line_is_never_read_out():
    """Gemini's reply once ended at "ACTION mail", and Abdoh said "ACTION mail" (story 203)."""
    sentences, actions = run(["Let me look.\n", "ACTION mail"])
    assert sentences == ["Let me look."] and actions == []
    sentences, actions = run(["`ACTION mail: trash | 1884`\n", "**ACTION timer**: 5 minutes\n",
                              "- ACTION note: buy milk\n", "Done."],
                             allowed=[*ACTION_HELP, "mail"])  # fmt: skip
    assert actions == [("mail", "trash | 1884"), ("timer", "5 minutes"), ("note", "buy milk")]
    assert sentences == ["Done."]
    sentences, _ = run(["Action movies are fun.\n"])  # a sentence that only starts like one
    assert sentences == ["Action movies are fun."]
