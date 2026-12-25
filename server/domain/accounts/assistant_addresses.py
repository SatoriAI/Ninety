"""The two addresses of an assistant, read by one parser: the gate that stores them, the hosts a
consent screen shows and the loopback warning all get the host from here.

Only what every reader agrees on is let through. A browser reads a backslash as a slash, drops
whitespace, sets userinfo aside and turns `2130706433` into an address, so each of those is
refused and never interpreted."""

import re
from dataclasses import dataclass
from ipaddress import AddressValueError, IPv4Address, IPv6Address
from urllib.parse import parse_qsl

MOST_ADDRESS, MOST_HOST, MOST_PORT = 512, 253, 65535
# Visible ASCII without the backslash and without `#`: no fragment, no whitespace, no control.
ADDRESS = re.compile(
    r"(?P<scheme>https|http)://(?P<host>[a-z0-9.-]+|\[[0-9a-f:]+\])(?::(?P<port>[0-9]{1,5}))?"
    r"(?:/[!-\"$->@-\[\]-~]*)?(?:\?(?P<query>[!-\"$-\[\]-~]*))?"
)
LABELS = re.compile(r"[a-z0-9-]+(\.[a-z0-9-]+)*")
# What a browser takes for a number, and with it the whole host for an IPv4 address.
NUMBER = re.compile(r"0x[0-9a-f]*|[0-9]+")
ANSWER_PARAMETERS = {"code", "state", "iss", "error", "error_description"}


class NotStorable(ValueError):
    """What was asked cannot be stored as the contract promises it. It names the field."""


@dataclass(frozen=True)
class Address:
    host: str
    loopback: bool
    query: str | None


def read_address(address: str, field: str, *, loopback_http: bool = False) -> Address:
    """The parts of an address as a browser sees them too, or `NotStorable`."""
    matched = ADDRESS.fullmatch(address)
    if matched is None or len(address) > MOST_ADDRESS or int(matched["port"] or 0) > MOST_PORT:
        raise NotStorable(field)
    host = canonical_host(matched["host"])
    if host is None or len(host) > MOST_HOST:
        raise NotStorable(field)
    loopback = is_loopback(host)
    if matched["scheme"] == "http" and not (loopback_http and loopback):
        raise NotStorable(field)
    return Address(host, loopback, matched["query"])


def canonical_host(host: str) -> str | None:
    """The host when it is spelled the one way a browser would print it; None otherwise."""
    if host.startswith("["):
        try:
            literal = host[1:-1]
            return literal if str(IPv6Address(literal)) == literal else None
        except AddressValueError:
            return None
    if LABELS.fullmatch(host) is None:
        return None
    if NUMBER.fullmatch(host.rpartition(".")[2]):
        try:
            return host if str(IPv4Address(host)) == host else None
        except AddressValueError:
            return None
    return host


def is_loopback(host: str) -> bool:
    """Whether the answer stays on the user's own device, where nothing proves who receives it."""
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        return (IPv6Address(host) if ":" in host else IPv4Address(host)).is_loopback
    except AddressValueError:
        return False


def host_of(address: str) -> str:
    """Of an address that was stored, and so passed `read_address`."""
    return read_address(address, "address", loopback_http=True).host


def carries_an_answer(query: str | None) -> bool:
    """Whether a redirect address already has a parameter of the answer, whose second copy a
    client could read in place of ours."""
    return any(
        name in ANSWER_PARAMETERS
        for separator in "&;"
        for name, _ in parse_qsl(query or "", keep_blank_values=True, separator=separator)
    )
