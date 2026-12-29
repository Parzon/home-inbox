import threading

import pytest

from home_inbox.guard import FUNNEL_HEADER, RateLimit, allowed_hosts, check_size, check_source

HOSTS = allowed_hosts(8088, iter(["Home.Example", "home.example:8443"]))


def test_extra_names_with_and_without_a_port():
    for host in ("home.example", "HOME.example:8443", "LOCALHOST:8088"):
        assert check_source({"host": host}, HOSTS) is None
    for host in ("home.example:443", "127.0.0.1", "127.0.0.1:80880", "127.0.0.1:8088, home.example"):
        assert check_source({"host": host}, HOSTS).status == 403


@pytest.mark.parametrize("value", ["", "?0", "?1"])
def test_the_funnel_mark_counts_whatever_it_says(value):
    refusal = check_source({"host": "home.example", FUNNEL_HEADER: value}, HOSTS)
    assert refusal.status == 403
    assert refusal.error


def test_the_limit_is_the_last_size_that_is_allowed():
    assert check_size({"content-length": "0"}, 10) is None
    assert check_size({"content-length": "000010"}, 10) is None
    assert check_size({"content-length": "11"}, 10).status == 413
    assert check_size({"content-length": "9"}, 10) is None


def test_a_number_with_thousands_of_digits_is_too_large():
    assert check_size({"content-length": "9" * 10_000}, 10).status == 413
    assert check_size({"content-length": "0" * 10_000 + "9"}, 10) is None


@pytest.mark.parametrize("value", ["", " 5", "+5", "5.0", "0x5", "٥", "²", "5_0"])
def test_lengths_that_are_no_numbers(value):
    assert check_size({"content-length": value}, 100).status == 411


def test_a_chunked_body_is_refused_before_its_size():
    assert check_size({"transfer-encoding": "", "content-length": "999"}, 10).status == 411


def test_the_window_slides():
    limit = RateLimit(3, 10)
    assert [limit.take(second) for second in (0.0, 4.0, 8.0)] == [0, 0, 0]
    assert limit.take(9.9) == 1
    assert limit.take(10.0) == 0
    assert limit.take(10.0) == 4
    assert limit.take(13.25) == 1
    assert limit.take(14.0) == 0
    assert limit.take(100.0) == 0


def test_a_part_of_a_second_is_rounded_up():
    limit = RateLimit(1, 2.5)
    assert limit.take(1000.0) == 0
    assert limit.take(1000.0) == 3
    assert limit.take(1002.25) == 1
    assert limit.take(1002.5) == 0


def test_many_threads_at_the_same_moment():
    limit = RateLimit(50, 60)
    barrier = threading.Barrier(10)
    results = []

    def take():
        barrier.wait()
        for _ in range(20):
            results.append(limit.take(5.0))

    threads = [threading.Thread(target=take) for _ in range(10)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results.count(0) == 50
