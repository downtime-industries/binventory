"""Slows down password guessing. In-process only: counts reset on restart and
aren't shared between workers."""

import ipaddress
import time
from collections import OrderedDict
from typing import Optional

from fastapi import Request

WINDOW_SECONDS = 15 * 60
MAX_PER_ACCOUNT_AND_IP = 10
MAX_PER_IP = 50
MAX_KEYS = 10_000


def client_ip(request: Request) -> Optional[str]:
    """The caller's address, or None if it can't be told apart from others.

    CF-Connecting-IP is set by Cloudflare, but anyone who can reach the app
    without going through the tunnel can forge it.
    """
    try:
        ip = ipaddress.ip_address(request.headers.get("cf-connecting-ip", ""))
    except ValueError:
        try:
            ip = ipaddress.ip_address(request.client.host if request.client else "")
        except ValueError:
            return None
        # Probably a proxy that everyone shares. Counting it would let one
        # attacker lock out every user, the admin included.
        if not ip.is_global:
            return None
    ip = getattr(ip, "ipv4_mapped", None) or ip
    # One IPv6 customer usually holds a whole /64.
    if ip.version == 6:
        return str(ipaddress.ip_network((ip, 64), strict=False))
    return str(ip)


class LoginThrottle:
    """There is deliberately no limit per account across all addresses, since
    that would let anyone lock the account's owner out."""

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._counts: OrderedDict[tuple, tuple[int, float]] = OrderedDict()

    def _count(self, key: tuple) -> int:
        count, started = self._counts.get(key, (0, 0.0))
        return count if self._clock() - started < WINDOW_SECONDS else 0

    def _set(self, key: tuple, count: int) -> None:
        started = self._counts[key][1] if self._count(key) else self._clock()
        self._counts[key] = (count, started)
        self._counts.move_to_end(key)
        while len(self._counts) > MAX_KEYS:
            self._counts.popitem(last=False)

    @staticmethod
    def _keys(email: str, ip: str) -> tuple[tuple, tuple]:
        return (ip, email.strip().lower()[:254]), (ip,)

    def attempt(self, email: str, ip: Optional[str]) -> bool:
        """Counts an attempt before its password is checked, so that parallel
        guesses can't all slip in under the limit. False means refuse it."""
        if ip is None:
            return True
        account, address = self._keys(email, ip)
        if self._count(address) >= MAX_PER_IP or self._count(account) >= MAX_PER_ACCOUNT_AND_IP:
            return False
        self._set(account, self._count(account) + 1)
        self._set(address, self._count(address) + 1)
        return True

    def succeeded(self, email: str, ip: Optional[str]) -> None:
        """Only this attempt is taken off the address's count, so signing in to
        an account of one's own doesn't buy more guesses at others."""
        if ip is None:
            return
        account, address = self._keys(email, ip)
        self._counts.pop(account, None)
        if self._count(address):
            self._set(address, self._count(address) - 1)


login_throttle = LoginThrottle()
# For two-factor codes: see auth/confirm.py.
code_throttle = LoginThrottle()
