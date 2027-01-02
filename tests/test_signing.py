"""Signatures: the examples of RFC 8032, and what must not pass."""

from __future__ import annotations

import pytest

from void.signing import public_key, sign, statement, verify

# RFC 8032, section 7.1, tests 1 to 3: secret, public, message, signature.
EXAMPLES = [
    (
        "9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60",
        "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a",
        "",
        "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b",
    ),
    (
        "4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb",
        "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c",
        "72",
        "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00",
    ),
    (
        "c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b85ce3a2e0b4458f7",
        "fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025",
        "af82",
        "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a",
    ),
]


@pytest.mark.parametrize(("secret", "public", "message", "signature"), EXAMPLES)
def test_the_examples_of_the_standard(secret: str, public: str, message: str, signature: str) -> None:
    key, text = bytes.fromhex(secret), bytes.fromhex(message)
    assert public_key(key).hex() == public
    assert sign(key, text).hex() == signature
    assert verify(bytes.fromhex(public), text, bytes.fromhex(signature))


def test_nothing_else_passes() -> None:
    secret = bytes(range(32))
    public, text = public_key(secret), statement("1.2.3", "ab" * 32, "cd" * 20)
    good = sign(secret, text)
    assert verify(public, text, good)
    assert not verify(public, statement("1.2.4", "ab" * 32, "cd" * 20), good)
    assert not verify(public, statement("1.2.3", "ab" * 32, "ce" * 20), good)
    assert not verify(public_key(bytes(32)), text, good)
    assert not verify(public, text, good[:-1] + bytes([good[-1] ^ 1]))
    assert not verify(public, text, bytes([good[0] ^ 1]) + good[1:])
    assert not verify(public, text, b"") and not verify(b"", text, good)
    assert not verify(b"\xff" * 32, text, good)
    # The same signature with a larger number in it, which the standard forbids.
    large = int.from_bytes(good[32:], "little") + 2**252 + 27742317777372353535851937790883648493
    assert not verify(public, text, good[:32] + large.to_bytes(32, "little"))
