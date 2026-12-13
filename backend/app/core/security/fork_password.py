"""Verifier for the fork's legacy web-cabinet password hashes.

The fork hashed scrypt(password + ":" + crypt_key) and stored
``scrypt$N$r$p$salt_b64url$digest_b64url``. Upstream's own password_hash uses a
different scheme, so migrated client hashes live in the user_password_legacy
sidecar and are checked here. Timing is kept uniform with a dummy target.
"""

import hashlib
import hmac
from typing import Final

_DUMMY_HASH: Final[str] = (
    "scrypt$16384$8$1$3iwxPRaFhgkuspbRjZ9Srg$t03rWms5Y1agfpb43HVmcZ2bAl4Fhjdv6r8WHNCxoUNbhlOBIXAwovLBu_3NS6SGUGmVDxlumdGB39NT4cZZ7w"
)


def _b64url_decode(value: str) -> bytes:
    import base64

    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def verify_fork_password(password: str, password_hash: str, crypt_key: str) -> bool:
    target = password_hash or _DUMMY_HASH
    try:
        algorithm, n, r, p, salt_b64, digest_b64 = target.split("$", maxsplit=5)
        if algorithm != "scrypt":
            return False
        expected = _b64url_decode(digest_b64)
        check = hashlib.scrypt(
            password=f"{password}:{crypt_key}".encode("utf-8"),
            salt=_b64url_decode(salt_b64),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(expected),
        )
        return hmac.compare_digest(expected, check) and bool(password_hash)
    except Exception:
        return False
