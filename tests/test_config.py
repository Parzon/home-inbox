from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from home_inbox.config import ConfigError, Rule, load_config, parse_config

HOME = Path("/home/owner")
FOLDER = Path("/srv/inbox")


def parse(text):
    return parse_config(text, home=HOME, folder=FOLDER)


def problems(text):
    with pytest.raises(ConfigError) as caught:
        parse(text)
    return caught.value.problems


def places(text):
    return sorted(problem.split(": ")[0] for problem in problems(text))


def test_an_empty_file_gives_the_defaults_and_no_rules():
    config = parse("")
    assert (config.port, config.time_zone, config.extra_hosts, config.rules) == (
        9950,
        ZoneInfo("UTC"),
        (),
        (),
    )
    assert config.model_url == "http://127.0.0.1:9931"
    assert config.paths.data == Path("/home/owner/.local/share/home-inbox")
    assert config.paths.ideas == Path("/opt/killer-projects/ideas")


def test_settings_replace_the_defaults():
    config = parse(
        """
        [server]
        port = 8088
        time_zone = "Asia/Kolkata"
        extra_hosts = ["Box.Example.ts.net"]
        model_url = "http://localhost:8001/"
        [paths]
        notes = "~/n"
        data = "data"
        """
    )
    assert (config.port, config.time_zone) == (8088, ZoneInfo("Asia/Kolkata"))
    assert config.extra_hosts == ("box.example.ts.net",)
    assert config.model_url == "http://localhost:8001"
    assert (config.paths.notes, config.paths.data) == (Path("/home/owner/n"), Path("/srv/inbox/data"))


def test_rules_keep_the_order_of_the_file():
    text = """
        [[rule]]
        word = "Recipe"
        to = "notes"
        folder = "~/recipes"
        [[rule]]
        kind = "link"
        to = "reading-list"
        """
    assert parse(text).rules == (
        Rule("notes", word="recipe", folder=Path("/home/owner/recipes")),
        Rule("reading-list", kind="link"),
    )


def test_all_problems_are_reported_together():
    text = (
        '[server]\nport = 80\ncolour = "red"\n[paths]\nideas = ""\n[[rule]]\nkind = "video"\nto = "notes"\n'
    )
    assert places(text) == ["paths.ideas", "rule[0].kind", "server.colour", "server.port"]


def test_what_a_rule_needs():
    assert problems('[[rule]]\nword = "idea"\n') == ["rule[0].to: missing"]
    assert problems('[[rule]]\nto = "ideas"\n') == ["rule[0]: needs a kind or a word"]
    assert places('[[rule]]\nword = "idea"\nto = "trash"\n') == ["rule[0].to"]
    assert places('[[rule]]\nword = "two words"\nto = "ideas"\n') == ["rule[0].word"]


def test_what_does_not_fit_together():
    assert places('[[rule]]\nkind = "image"\nto = "ideas"\n') == ["rule[0].to"]
    assert places('[[rule]]\nkind = "text"\nto = "ideas"\nfolder = "x"\n') == ["rule[0].folder"]


@pytest.mark.parametrize(
    "url",
    [
        "https://127.0.0.1:9931",
        "http://model.example",
        "http://127.0.0.1.example",
        "http://localhost@evil.example",
    ],
)
def test_questions_never_leave_this_machine(url):
    assert places(f'[server]\nmodel_url = "{url}"\n') == ["server.model_url"]


def test_text_that_is_not_toml():
    [problem] = problems("[server\nport = 1")
    assert problem.startswith("inbox: not valid TOML: ")


def test_loading_a_file_uses_its_own_folder(tmp_path):
    path = tmp_path / "inbox.toml"
    path.write_text('[paths]\nnotes = "notes"\n', encoding="utf-8")
    assert load_config(path, home=HOME).paths.notes == tmp_path / "notes"
    with pytest.raises(ConfigError) as caught:
        load_config(tmp_path / "none.toml", home=HOME)
    [problem] = caught.value.problems
    assert problem.startswith(str(tmp_path / "none.toml"))


def test_the_example_file_is_valid():
    config = load_config(Path(__file__).parent.parent / "inbox.example.toml", home=HOME)
    assert config.rules == (
        Rule("ideas", word="idea"),
        Rule("reading-list", word="read"),
        Rule("reading-list", kind="link"),
    )
