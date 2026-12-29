import pytest

from home_inbox.items import SourceError
from home_inbox.model import (
    MOST_ANSWER_CHARACTERS,
    MOST_TOKENS,
    SYSTEM_PROMPT,
    ask_model,
    build_request,
    read_answer,
)


def reply(content):
    message = {"role": "assistant", "content": content, "reasoning_content": "Let me think."}
    return {"choices": [{"index": 0, "finish_reason": "stop", "message": message}]}


def test_the_request_has_no_tools_and_little_thinking():
    assert build_request("क्यों?") == {
        "model": "glimmer",
        "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": "क्यों?"}],
        "max_tokens": MOST_TOKENS,
        "reasoning_effort": "low",
        "temperature": 0.4,
        "stream": False,
    }


def test_the_answer_can_be_read_aloud():
    assert read_answer(reply("**Yes.**\n- It is\n")) == "Yes. It is"


def test_a_long_answer_is_cut():
    answer = read_answer(reply("This is a sentence. " * 100))
    assert len(answer) <= MOST_ANSWER_CHARACTERS
    assert answer.endswith("This is a sentence.")


@pytest.mark.parametrize(
    "value",
    [reply(""), reply(None), reply(" \n"), {}, {"choices": []}, {"error": "x"}, [], None, {"choices": [{}]}],
)
def test_a_reply_without_an_answer(value):
    with pytest.raises(SourceError) as caught:
        read_answer(value)
    assert "think" not in str(caught.value)


def test_asking_once():
    calls = []

    def post(url, payload, timeout_seconds):
        calls.append((url, payload, timeout_seconds))
        return reply("Because.")

    assert ask_model("Why?", post=post, url="http://127.0.0.1:9931", timeout_seconds=30) == "Because."
    assert calls == [("http://127.0.0.1:9931/v1/chat/completions", build_request("Why?"), 30)]


def test_a_server_that_is_down():
    calls = []

    def post(url, payload, timeout_seconds):
        calls.append(url)
        raise SourceError("does not answer")

    with pytest.raises(SourceError, match="does not answer"):
        ask_model("Why?", post=post, url="http://127.0.0.1:9931", timeout_seconds=30)
    assert len(calls) == 1
