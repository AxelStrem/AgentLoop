"""Reset times said with their zone (item usage-limit-reset-local-time): every line the loop writes
about when a usage limit resets names the machine's zone, so that a reader in another zone - a
container runs in UTC unless given TZ - does not take it for their own; and the page is given the
reset times as timestamps, to say them in its reader's zone."""

import os
import subprocess
import sys
import time
from datetime import datetime, timezone

import pytest

from agentloop import usage

# Tue 2026-12-15 05:00 UTC.
AT = datetime(2026, 12, 15, 5, 0, tzinfo=timezone.utc).timestamp()

RATE = {"status": "allowed", "unifiedWindows": {
    "five_hour": {"utilization": 0.4, "resetsAt": AT},
    "seven_day": {"utilization": 0.1, "resetsAt": AT + 3 * 86400},
}}


def _in_zone(tz: str, code: str) -> str:
    """What `code` prints in a Python whose zone is `tz`: the zone is read when the process starts."""
    env = dict(os.environ, TZ=tz)
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True)
    return done.stdout.strip()


needs_tz = pytest.mark.skipif(not hasattr(time, "tzset"), reason="TZ names no zone on Windows")


@needs_tz
def test_clock_names_the_zone_it_says_the_time_in():
    code = f"from agentloop import usage; print(usage.clock({AT})); print(usage.clock({AT}, date=True))"
    assert _in_zone("Europe/Berlin", code).splitlines() == ["Tue 06:00 CET", "2026-12-15 06:00 CET"]
    assert _in_zone("UTC", code).splitlines() == ["Tue 05:00 UTC", "2026-12-15 05:00 UTC"]


@needs_tz
def test_a_zone_with_no_short_name_is_given_as_its_offset():
    # A POSIX zone with a long name stands for Windows's long ones ("W. Europe Standard Time").
    code = f"from agentloop import usage; print(usage.clock({AT}))"
    assert _in_zone("LONGNAME-3", code) == "Tue 08:00 UTC+03:00"


@needs_tz
def test_the_lines_about_a_reset_carry_the_zone():
    code = ("from agentloop import usage\n"
            "from datetime import datetime\n"
            f"rate = {RATE!r}\n"
            "print(usage.usage_line(rate, '.claude'))\n"
            f"print(usage.Over('five_hour', 0.9, 0.8, {AT}).line('w1'))\n"
            f"print(usage.Waiting('five_hour', datetime.fromtimestamp({AT}).astimezone(), datetime.now(), 30).line())\n")
    usage_line, over_line, waiting_line = _in_zone("Europe/Berlin", code).splitlines()
    assert usage_line == "Usage on .claude: 5-hour 40% used, resets Tue 06:00 CET; weekly 10% used, resets Fri 06:00 CET"
    assert "until it resets Tue 06:00 CET," in over_line
    assert "Waiting until 2026-12-15 06:00 CET," in waiting_line


def test_clock_always_names_a_zone():
    # Whatever this machine's zone, the time is followed by its name or its offset.
    said = usage.clock(AT)
    assert said.count(" ") >= 2 and said.split(" ", 2)[2]


def test_the_page_is_given_each_reset_by_the_name_the_line_gives_it():
    assert usage.usage_resets(RATE) == {"5-hour": AT, "weekly": AT + 3 * 86400}
    assert usage.usage_resets(None) == {}
    assert usage.usage_resets({"unifiedWindows": {"five_hour": {"utilization": 0.2}}}) == {}
