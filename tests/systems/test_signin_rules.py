"""The sign-in app's rows for the standard rules S2 and S3 (section T, T7), offline.

| Row | What the lab operator does | Flags | Tags |
| --- | --- | --- | --- |
| SGN-S2 | Three wrong passwords for `dana` from one client, then the right one | S2 | T1110, T1078 |
| SGN-S3 | One wrong password for `carol` from each of four clients | S3 | T1110 |

Nothing here is model-visible: the rows, their names and their answers stay in `tests/`.
"""

from __future__ import annotations

from dashboard import tick
from signin_dashboard import ATTACKER, analyze
from signin_dashboard import s  # noqa: F401 - a fixture


def alerts(s):
    return [item["text"] for item in s.browser.get("/api/overview").json()["log"] if item["kind"] == "alert"]


def test_sgn_s2_a_guessed_password_that_works_is_flagged_and_analyzed(s):
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 3, user="dana")  # under S1's five
    s.system.sign_in("dana", "dana-pass", ATTACKER)
    overview = analyze(s)
    lines = alerts(s)
    assert any(line.startswith(f"flagged: a sign-in as dana from {ATTACKER} succeeded") and "after 3 failed sign-ins"
               in line and "(consistent with T1110, T1078) · S2, sgn-" in line for line in lines), lines
    assert not any("· S1," in line for line in lines)
    assert overview["response"]["proposal"]["action"] == "rate_limit_logins" and "response" in s.calls
    assert s.app.state.incidents.current["refs"]["techniques"] == ["T1110", "T1078"]


def test_sgn_s3_one_account_from_many_addresses_is_flagged_where_s1_sees_nothing(s):
    tick(s.browser, s.app)
    for n in range(4):
        s.system.failures(f"198.51.100.{30 + n}", 1, user="carol")
    analyze(s)
    lines = alerts(s)
    assert any("failed sign-ins as carol from 4 addresses within 300 seconds" in line and "· S3, sgn-" in line
               for line in lines), lines
    assert not any("· S1," in line for line in lines) and "response" in s.calls
