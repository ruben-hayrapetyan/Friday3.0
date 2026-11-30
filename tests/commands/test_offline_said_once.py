"""With no internet, every source unread is one line, the connectors (Slack, GitHub…) too (30 Nov, a tester's notes:
"Slack can't be read: Friday couldn't reach Slack: check the internet connection; GitHub can't be read: Friday couldn't
reach GitHub: …; GitHub 2 can't be read: …", "maybe this error msg could be made nicer"). The connectors say no
internet in their own words; those are no internet too."""

from friday.commands.fetching import failing_sources, is_offline
from friday.core.db import connect
from friday.integrations.base import ConnectorError


def test_a_connectors_no_internet_is_no_internet() -> None:
    said = str(ConnectorError("down", "Friday couldn't reach Slack: check the internet connection"))
    assert is_offline(said)
    assert not is_offline("Slack didn't answer in time: Friday tries again shortly")  # a slow server isn't
    assert not is_offline("Slack is having trouble (503): Friday tries again")


def test_three_unread_sources_are_one_line(tmp_path) -> None:  # noqa: ANN001
    conn = connect(tmp_path / "f.db")
    for n, name in enumerate(("Slack", "GitHub", "GitHub 2")):
        conn.execute(
            "INSERT INTO sources (id, user_id, name, kind, last_error, failures) VALUES (?, 1, ?, 'slack', ?, 9)",
            [n + 1, name, f"Friday couldn't reach {name.split()[0]}: check the internet connection"],
        )
    said = failing_sources(conn, 1)
    assert said == [
        "Friday can't reach the internet, so Slack, GitHub and GitHub 2 weren't read. It keeps planning with what it "
        "has and reads again once you're back online."
    ]
