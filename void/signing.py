"""Ed25519 signatures (RFC 8032, section 6) for the releases of V.O.I.D.

The secret key never leaves the PC of whoever makes the releases, and GitHub never sees it. So somebody who got hold of
the GitHub account could publish a file there, but no V.O.I.D. would take it. scripts/sign_release.py signs,
void/updates.py checks. Written out here instead of a package, because checking one signature is all that is needed.
"""

from __future__ import annotations

import hashlib

_P = 2**255 - 19
_Q = 2**252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, -1, _P) % _P
_ROOT = pow(2, (_P - 1) // 4, _P)

Point = tuple[int, int, int, int]
"""x, y, z and x*y/z: with z the slow divisions are put off to the end."""


def _add(a: Point, b: Point) -> Point:
    m, n = (a[1] - a[0]) * (b[1] - b[0]) % _P, (a[1] + a[0]) * (b[1] + b[0]) % _P
    c, d = 2 * a[3] * b[3] * _D % _P, 2 * a[2] * b[2] % _P
    e, f, g, h = n - m, d - c, d + c, n + m
    return e * f % _P, g * h % _P, f * g % _P, e * h % _P


def _times(number: int, point: Point) -> Point:
    total: Point = (0, 1, 1, 0)
    while number > 0:
        if number & 1:
            total = _add(total, point)
        point = _add(point, point)
        number >>= 1
    return total


def _same(a: Point, b: Point) -> bool:
    return (a[0] * b[2] - b[0] * a[2]) % _P == 0 and (a[1] * b[2] - b[1] * a[2]) % _P == 0


def _x_of(y: int, odd: int) -> int | None:
    if y >= _P:
        return None
    square = (y * y - 1) * pow(_D * y * y + 1, -1, _P) % _P
    if square == 0:
        return None if odd else 0
    x = pow(square, (_P + 3) // 8, _P)
    if (x * x - square) % _P != 0:
        x = x * _ROOT % _P
    if (x * x - square) % _P != 0:
        return None
    return _P - x if x & 1 != odd else x


_BASE_Y = 4 * pow(5, -1, _P) % _P
_BASE_X = _x_of(_BASE_Y, 0) or 0
_BASE: Point = (_BASE_X, _BASE_Y, 1, _BASE_X * _BASE_Y % _P)


def _pack(point: Point) -> bytes:
    z = pow(point[2], -1, _P)
    x, y = point[0] * z % _P, point[1] * z % _P
    return (y | ((x & 1) << 255)).to_bytes(32, "little")


def _unpack(data: bytes) -> Point | None:
    whole = int.from_bytes(data, "little")
    y = whole & ((1 << 255) - 1)
    x = _x_of(y, whole >> 255)
    return None if x is None else (x, y, 1, x * y % _P)


def _number(data: bytes) -> int:
    return int.from_bytes(hashlib.sha512(data).digest(), "little") % _Q


def _spread(secret: bytes) -> tuple[int, bytes]:
    if len(secret) != 32:
        raise ValueError("a secret key has 32 bytes")
    half = hashlib.sha512(secret).digest()
    a = int.from_bytes(half[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    return a, half[32:]


def public_key(secret: bytes) -> bytes:
    return _pack(_times(_spread(secret)[0], _BASE))


def sign(secret: bytes, message: bytes) -> bytes:
    a, prefix = _spread(secret)
    public = _pack(_times(a, _BASE))
    r = _number(prefix + message)
    first = _pack(_times(r, _BASE))
    return first + ((r + _number(first + public + message) * a) % _Q).to_bytes(32, "little")


def verify(public: bytes, message: bytes, signature: bytes) -> bool:
    if len(public) != 32 or len(signature) != 64:
        return False
    a, first = _unpack(public), _unpack(signature[:32])
    s = int.from_bytes(signature[32:], "little")
    if a is None or first is None or s >= _Q:
        return False
    h = _number(signature[:32] + public + message)
    return _same(_times(s, _BASE), _add(first, _times(h, a)))


def statement(version: str, sha256: str, commit: str) -> bytes:
    """What is signed for a release: its number, its setup program and the commit it was made from."""
    return f"V.O.I.D. release\nversion {version}\nsha256 {sha256}\ncommit {commit}\n".encode()
