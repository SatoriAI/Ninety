"""What the privacy page promises about time is what the server does."""

import re

from server.config.settings import REPOSITORY_ROOT
from server.domain.accounts.assistant_requests import REQUEST_LIFETIME
from server.domain.accounts.connections import DELETION_DELAY
from server.domain.accounts.sessions import SESSION_LIFETIME
from server.domain.accounts.signing_in import SIGN_IN_LIFETIME
from server.domain.hevy_routines.copying import COPY_KEPT_FOR
from server.domain.webhooks.recording import RETENTION
from server.domain.workouts import forgetting

PAGE = "app/src/features/privacy/retention.ts"
DAY, MINUTE = 24 * 60 * 60, 60
KEPT_BY_THE_SERVER = {
    "notificationDays": ("webhooks.recording.RETENTION", RETENTION, DAY),
    # Of the module that uses it, so that one of its own there would be compared.
    "otherWorkoutDays": ("workouts.forgetting.RETENTION", vars(forgetting)["RETENTION"], DAY),
    "copyDays": ("hevy_routines.copying.COPY_KEPT_FOR", COPY_KEPT_FOR, DAY),
    "sessionDays": ("accounts.sessions.SESSION_LIFETIME", SESSION_LIFETIME, DAY),
    "signInMinutes": ("accounts.signing_in.SIGN_IN_LIFETIME", SIGN_IN_LIFETIME, MINUTE),
    "assistantRequestMinutes": (
        "accounts.assistant_requests.REQUEST_LIFETIME",
        REQUEST_LIFETIME,
        MINUTE,
    ),
    "lostAccessDays": ("accounts.connections.DELETION_DELAY", DELETION_DELAY, DAY),
}


def promised() -> dict[str, int]:
    source = (REPOSITORY_ROOT / PAGE).read_text()
    table = re.search(r"export const RETENTION = \{\n(.*?)\n\} as const;", source, re.DOTALL)
    assert table, f"{PAGE} has no table `RETENTION` any more"
    entries = [re.fullmatch(r"  (\w+): (\d+),", line) for line in table[1].splitlines()]
    assert all(entries), f"`RETENTION` of {PAGE} has a line that is not `name: number,`"
    return {entry[1]: int(entry[2]) for entry in entries if entry}


def test_the_privacy_page_promises_the_times_the_server_keeps() -> None:
    page = promised()
    apart = sorted(page.keys() ^ KEPT_BY_THE_SERVER.keys())
    assert not apart, f"{apart} is only in {PAGE}, or only in `KEPT_BY_THE_SERVER` here"
    differing = [
        f"{name} is {page[name]} in {PAGE} and {kept.total_seconds() / unit:g} in {constant}"
        for name, (constant, kept, unit) in KEPT_BY_THE_SERVER.items()
        if kept.total_seconds() != page[name] * unit
    ]
    assert not differing, "; ".join(differing)
