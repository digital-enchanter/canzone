# This file is part of our own version of Lollypop, started 26 Dec 2026.
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
# You should have received a copy of the GNU General Public License
# along with this program. If not, see <http://www.gnu.org/licenses/>.

import json
import re

from lollypop.wall_lookup import fetch

"""
    Is there a newer version? Asked only for those who switched it on, once a
    day at most, and nothing goes along but the program's own name and
    version, as a browser says its own. It only tells: nothing is downloaded
    and nothing installed.
    Nothing here knows the window: it can be tried by itself.
"""

NEWEST = "https://api.github.com/repos/digital-enchanter/canzone/" \
    "releases/latest"
DAY = 24 * 3600


def number(version):
    """
        A version as something that can be compared
        @param version as str => "v1.2.0", "1.10"
        @return (int)/None => None: that is no version
    """
    found = re.match(r"^v?(\d+(?:\.\d+)*)$", str(version).strip())
    if found is None:
        return None
    numbers = [int(n) for n in found.group(1).split(".")][:4]
    return tuple(numbers + [0] * (4 - len(numbers)))


def is_newer(said, have):
    """
        True if the first version is newer than the second
        @param said as str
        @param have as str
        @return bool
    """
    (a, b) = (number(said), number(have))
    return a is not None and b is not None and a > b


def is_due(asked, time):
    """
        A day has gone by. A clock that was set back doesn't silence it for
        years
        @param asked as int => when it was asked last, seconds since 1970
        @param time as int
        @return bool
    """
    return not 0 <= time - asked < DAY


def newest(agent, get=fetch):
    """
        Ask which version is the newest
        @param agent as str
        @param get as callable => stands in for the web in tests
        @return str/None => "1.2.0"; None if nobody answered
    """
    (status, answer, wait) = get(NEWEST, agent, 400000)
    if status != 200 or not answer:
        return None
    try:
        said = json.loads(answer.decode("utf-8"))
        if said.get("draft") or said.get("prerelease"):
            return None
        version = str(said.get("tag_name", "")).strip()
    except (ValueError, AttributeError):
        return None
    return version.lstrip("v") if number(version) else None
