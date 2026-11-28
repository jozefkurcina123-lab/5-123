"""Hashovanie hesiel cez scrypt zo štandardnej knižnice (pamäťovo náročný KDF, bez cudzích závislostí).

Formát uloženého hashu: scrypt$N$r$p$salt_b64$hash_b64, takže parametre sa dajú neskôr zvýšiť
bez zneplatnenia starých hesiel.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

N, R, P = 2**14, 8, 1
SALT_BYTES, KEY_BYTES = 16, 32
MAX_PASSWORD_BYTES = 1024  # horný limit, aby sa dlhým heslom nedal zahltiť server


def _derive(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, dklen=KEY_BYTES, maxmem=128 * n * r * 2)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(SALT_BYTES)
    key = _derive(password, salt, N, R, P)
    return "scrypt${}${}${}${}${}".format(N, R, P, base64.b64encode(salt).decode(), base64.b64encode(key).decode())


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_b64, key_b64 = stored.split("$")
        if scheme != "scrypt" or len(password.encode()) > MAX_PASSWORD_BYTES:
            return False
        expected = base64.b64decode(key_b64)
        actual = _derive(password, base64.b64decode(salt_b64), int(n), int(r), int(p))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


# hash, ktorý nepatrí nikomu: pri neznámom e-maile overujeme proti nemu, aby odpoveď trvala rovnako dlho
DUMMY_HASH = hash_password(secrets.token_urlsafe(16))
