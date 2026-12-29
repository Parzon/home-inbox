import pytest

from home_inbox.guard import FUNNEL_HEADER, MOST_BYTES, RateLimit, allowed_hosts, check_size, check_source

HOSTS = allowed_hosts(9950, ["box.example.ts.net"])


def test_the_names_that_are_allowed():
    assert allowed_hosts(9950, ["box.example.ts.net"]) == {
        "127.0.0.1:9950",
        "localhost:9950",
        "box.example.ts.net",
    }


@pytest.mark.parametrize("host", ["127.0.0.1:9950", "localhost:9950", "Box.Example.ts.net"])
def test_an_allowed_name(host):
    assert check_source({"host": host}, HOSTS) is None


@pytest.mark.parametrize(
    "host", ["", "evil.example", "localhost", "localhost:9951", "box.example.ts.net.evil.example"]
)
def test_another_name_is_refused_without_repeating_it(host):
    refusal = check_source({"host": host}, HOSTS)
    assert refusal.status == 403
    assert refusal.error
    assert "evil" not in refusal.error
    assert check_source({}, HOSTS).status == 403


def test_nothing_comes_in_from_the_public_internet():
    assert check_source({"host": "box.example.ts.net", FUNNEL_HEADER: "?1"}, HOSTS).status == 403


def test_the_size_of_a_body():
    assert check_size({"content-length": str(MOST_BYTES["link"])}, MOST_BYTES["link"]) is None
    refusal = check_size({"content-length": str(MOST_BYTES["link"] + 1)}, MOST_BYTES["link"])
    assert refusal.status == 413
    assert str(MOST_BYTES["link"]) in refusal.error


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"content-length": "-1"},
        {"content-length": "5, 5"},
        {"content-length": "5", "transfer-encoding": "chunked"},
    ],
)
def test_a_body_of_unknown_size(headers):
    assert check_size(headers, 100).status == 411


def test_a_shortcut_in_a_loop_has_to_wait():
    limit = RateLimit(2, 60)
    assert [limit.take(0.0), limit.take(10.0)] == [0, 0]
    assert limit.take(20.5) == 40
    assert limit.take(60.0) == 0
    assert limit.take(60.0) == 10


def test_a_refused_request_is_not_counted():
    limit = RateLimit(1, 10)
    limit.take(0.0)
    for second in range(1, 10):
        assert limit.take(float(second)) == 10 - second
    assert limit.take(10.0) == 0
