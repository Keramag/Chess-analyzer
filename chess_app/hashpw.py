"""Password hashing for HTTP Basic auth: scrypt$<salt hex>$<key hex>.

Run as `python -m chess_app.hashpw`: reads the password from stdin, prints the APP_PASSWORD_HASH value.
"""

import hashlib
import hmac
import os
import re
import sys

KEY_BYTES = 32


def _derive(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=KEY_BYTES)


def make_hash(password: str) -> str:
    salt = os.urandom(16)
    return f"scrypt${salt.hex()}${_derive(password, salt).hex()}"


def parse_hash(value: str) -> tuple[bytes, bytes]:
    """Returns (salt, key); raises ValueError when the value is not a well-formed scrypt hash."""
    m = re.fullmatch(r"scrypt\$((?:[0-9a-f]{2})+)\$([0-9a-f]{%d})" % (2 * KEY_BYTES), value)
    if not m:
        raise ValueError("malformed password hash")
    return bytes.fromhex(m[1]), bytes.fromhex(m[2])


def verify(password: str, salt: bytes, key: bytes) -> bool:
    return hmac.compare_digest(_derive(password, salt), key)


if __name__ == "__main__":
    password = sys.stdin.read().rstrip("\r\n")
    if not password:
        sys.exit("hashpw: no password on stdin")
    print(make_hash(password))
