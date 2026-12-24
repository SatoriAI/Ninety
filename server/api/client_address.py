"""Which address a request is counted by."""

from ipaddress import IPv6Address, ip_address

from fastapi import Request

# An IPv6 address with an IPv4 one written into it.
MAX_ADDRESS_LENGTH = 45


def client_address(request: Request, behind_proxy: bool) -> str:
    # The socket's. The server is started with `--no-proxy-headers`, or it would put here what
    # `X-Forwarded-For` says.
    peer = request.client.host if request.client else ""
    # Anybody can send this header, so it counts only where the host's proxy overwrites it.
    forwarded = request.headers.get("x-real-ip") if behind_proxy else None
    return (forwarded and counted_as(forwarded)) or counted_as(peer) or peer


def counted_as(address: str) -> str | None:
    """None for what is not an address."""
    if len(address) > MAX_ADDRESS_LENGTH:
        return None
    try:
        parsed = ip_address(address)
    except ValueError:
        return None
    if not isinstance(parsed, IPv6Address):
        return str(parsed)
    if parsed.ipv4_mapped is not None:
        return str(parsed.ipv4_mapped)
    # One subscriber has a whole /64, and so a fresh address for every request.
    return parsed.exploded[:19]
