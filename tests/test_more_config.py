from pathlib import Path

import pytest

from home_inbox.config import ConfigError, Rule, load_config, parse_config

HOME = Path("/home/other")
FOLDER = Path("/etc/inbox")


def parse(text):
    return parse_config(text, home=HOME, folder=FOLDER)


def places(text):
    with pytest.raises(ConfigError) as caught:
        parse(text)
    assert str(caught.value) == "\n".join(caught.value.problems)
    return sorted(problem.split(": ")[0] for problem in caught.value.problems)


@pytest.mark.parametrize("port", ["true", "9950.0", '"9950"', "1023", "65536", "-1"])
def test_ports_that_are_none(port):
    assert places(f"[server]\nport = {port}\n") == ["server.port"]


@pytest.mark.parametrize("port", [1024, 65535])
def test_the_first_and_last_port(port):
    assert parse(f"[server]\nport = {port}\n").port == port


@pytest.mark.parametrize("zone", ['"Mars/Olympus"', '""', '"../etc/passwd"', "5", '"/etc/localtime"'])
def test_time_zones_that_do_not_exist(zone):
    assert places(f"[server]\ntime_zone = {zone}\n") == ["server.time_zone"]


@pytest.mark.parametrize(
    "hosts", ['"a.example"', "[1]", '["https://a.example"]', '["a.example/"]', '["a.example\\n"]', '[""]']
)
def test_hosts_that_are_none(hosts):
    assert places(f"[server]\nextra_hosts = {hosts}\n") == ["server.extra_hosts"]


@pytest.mark.parametrize(
    "url",
    ['"http://127.0.0.1:9931/v1"', '"http://127.0.0.1:9931\\n"', '"HTTP://x"', "1", '"http://10.0.0.1"'],
)
def test_model_addresses_that_are_refused(url):
    assert places(f"[server]\nmodel_url = {url}\n") == ["server.model_url"]


def test_a_model_address_without_port_and_with_slashes():
    assert parse('[server]\nmodel_url = "http://127.0.0.1//"\n').model_url == "http://127.0.0.1"


def test_every_kind_of_path():
    paths = parse('[paths]\nnotes = "~"\ndata = "~x/d"\nideas = "/i"\nqueues = "a/b"\n').paths
    assert (paths.notes, paths.data) == (HOME, FOLDER / "~x/d")
    assert (paths.ideas, paths.queues) == (Path("/i"), FOLDER / "a/b")
    assert paths.token == HOME / ".config/home-inbox/token"


def test_parts_of_the_wrong_kind():
    assert places("server = 1\npaths = []\nrule = 5\n") == ["paths", "rule", "server"]
    assert places('[rule]\nword = "a"\nto = "notes"\n') == ["rule"]
    assert places("rule = [1, 2]\n") == ["rule"]
    assert places("[rules]\na = 1\n") == ["rules"]


def test_a_mistake_in_one_rule_does_not_hide_another():
    text = """
        [[rule]]
        word = "a"
        colour = "red"
        to = "ideas"
        [[rule]]
        word = 5
        to = "ideas"
        [[rule]]
        kind = "file"
        to = "reading-list"
        [paths]
        inbox = "x"
        """
    assert places(text) == ["paths.inbox", "rule[0].colour", "rule[1].word", "rule[2].to"]


@pytest.mark.parametrize("word", ["", " idea", "a:b", "a,b", "a.b", "a\\n", "x" * 41])
def test_words_that_are_none(word):
    assert places(f'[[rule]]\nword = "{word}"\nto = "ideas"\n') == ["rule[0].word"]


def test_words_in_any_language_are_casefolded():
    rules = parse(
        '[[rule]]\nword = "STRASSE"\nto = "ideas"\n[[rule]]\nword = "कल्पना"\nkind = "audio"\nto = "ideas"\n'
    ).rules
    assert rules == (Rule("ideas", word="strasse"), Rule("ideas", kind="audio", word="कल्पना"))
    assert parse('[[rule]]\nword = "Straße"\nto = "ideas"\n').rules[0].word == "strasse"


def test_one_mistake_is_one_problem():
    assert places('[[rule]]\nkind = "image"\nto = "trash"\n') == ["rule[0].to"]
    assert places('[[rule]]\nkind = "image"\n') == ["rule[0].to"]
    assert places('[[rule]]\nkind = "video"\nto = "ideas"\n') == ["rule[0].kind"]
    assert places('[[rule]]\nword = "a"\nto = "trash"\nfolder = "x"\n') == ["rule[0].to"]
    assert places('[[rule]]\nword = "a"\nto = "notes"\nfolder = ""\n') == ["rule[0].folder"]


def test_a_kind_of_file_may_have_its_own_folder():
    assert parse('[[rule]]\nkind = "image"\nto = "notes"\nfolder = "pictures"\n').rules == (
        Rule("notes", kind="image", folder=FOLDER / "pictures"),
    )


def test_a_file_that_is_not_utf_8(tmp_path):
    path = tmp_path / "inbox.toml"
    path.write_bytes(b"# caf\xe9\n")
    with pytest.raises(ConfigError) as caught:
        load_config(path, home=HOME)
    [problem] = caught.value.problems
    assert problem.startswith(str(path))


def test_a_relative_file_name_still_gives_absolute_paths(tmp_path, monkeypatch):
    (tmp_path / "inbox.toml").write_text('[paths]\ndata = "d"\n')
    monkeypatch.chdir(tmp_path)
    assert load_config(Path("inbox.toml"), home=HOME).paths.data == tmp_path / "d"
