"""What an address in the settings may look like.

Spelled out and matched whole, not given to a parser: a parser quotes what it cannot read in its
error, and reads a password with an unescaped `@` as a password and a host, which every later error
about the connection would then print."""

import re

LABEL = "[a-z0-9]([a-z0-9-]*[a-z0-9])?"
PORT = "[1-9][0-9]{0,4}"
ORIGIN = re.compile(
    rf"(?P<scheme>https?)://(?P<host>{LABEL}(\.{LABEL})*|\[::1\])(:(?P<port>{PORT}))?/?"
)

# Only parameters that say nothing about where to connect, and only values the driver accepts: it
# quotes the others.
PARAMETER = (
    "(sslmode=(disable|allow|prefer|require|verify-ca|verify-full)"
    "|channel_binding=(disable|prefer|require)"
    "|connect_timeout=[0-9]{1,4})"
)
# Not visible ASCII, or a character that could end the user name or the password early. Such a one
# must be percent-encoded.
ESCAPED = r"\x00-\x20\x7f-\U0010ffff#/?@"
DATABASE = re.compile(
    rf"postgresql(\+psycopg)?://(?P<user>[^{ESCAPED}:]+)(:(?P<password>[^{ESCAPED}]*))?"
    r"@(?P<host>[A-Za-z0-9._-]+|\[[0-9A-Fa-f:.]+\])"
    rf"(:(?P<port>{PORT}))?/[A-Za-z0-9_.-]+(\?{PARAMETER}(&{PARAMETER})*)?"
)


def matched(address: re.Pattern[str], value: str) -> re.Match[str] | None:
    found = address.fullmatch(value)
    return None if found is None or int(found["port"] or 1) > 65535 else found
