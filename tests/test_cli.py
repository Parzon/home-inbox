from home_inbox.__main__ import main


def test_running_without_arguments_shows_the_help(capsys):
    assert main([]) == 0
    assert "usage: home_inbox" in capsys.readouterr().out
