"""Sums that V.O.I.D. works out itself. A language model guesses at arithmetic, and a small one guesses wrong.

Only what stands plainly in the request: "17 percent of 2,340", "1234 * 56", "2340 minus 15 %". The result is handed to
the model as a fact, which then answers in its own words.
"""

from __future__ import annotations

import ast
import operator
import re
from collections.abc import Callable
from decimal import Decimal, DivisionByZero, InvalidOperation, Overflow, localcontext

_NUMBER = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
_PERCENT = r"(?:%|per\s?cent)"
_OF = re.compile(
    rf"(?<![\w.,])({_NUMBER})\s*{_PERCENT}\s+(?:of|from)\s+(?:[$\u20ac\u00a3\u20b9]\s*)?({_NUMBER})(?![\d%])",
    re.I,
)
_CHANGED = re.compile(
    rf"(?<![\w.,])({_NUMBER})\s*(plus|minus|less|\+|-|\u2212)\s*({_NUMBER})\s*{_PERCENT}", re.I
)
_WORDS = {
    r"\bplus\b": "+", r"\bminus\b": "-", r"\b(?:times|multiplied\s+by)\b": "*", r"\bdivided\s+by\b": "/",
    "\u00d7": "*", "\u00f7": "/", "\u2212": "-", r"(?<=\d)\s*x\s*(?=\d)": "*", r"\^": "**",
}  # fmt: skip
_SUM = re.compile(r"(?<![\w.:/-])[\d(][\d\s.()+*/-]*[\d)](?![\w:/-])")
_DO: dict[type[ast.operator], Callable[[Decimal, Decimal], Decimal]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}


def _value(text: str) -> Decimal:
    return Decimal(text.replace(",", ""))


def _said(value: Decimal) -> str:
    rounded = round(value, 6)
    whole, _, rest = f"{rounded:,f}".partition(".")
    return f"{whole}.{rest.rstrip('0')}".rstrip(".")


def _work(node: ast.AST) -> Decimal:
    if isinstance(node, ast.Constant) and isinstance(node.value, int | float):
        return Decimal(str(node.value))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -_work(node.operand)
    if isinstance(node, ast.BinOp):
        left, right = _work(node.left), _work(node.right)
        if isinstance(node.op, ast.Pow):
            if right != int(right) or abs(right) > 64 or abs(left) > 10**6:
                raise ValueError("too large")
            return left ** int(right)
        if type(node.op) in _DO:
            return _DO[type(node.op)](left, right)
    raise ValueError("not a sum")


def sums(text: str) -> list[str]:
    """Each sum in the request with its exact result, as "17% of 2,340 = 397.8"."""
    if len(text) > 2_000:
        return []
    found: list[str] = []
    with localcontext() as context:
        context.prec = 40
        try:
            for share, whole in _OF.findall(text):
                found.append(f"{share}% of {whole} = {_said(_value(share) * _value(whole) / 100)}")
            for whole, way, share in _CHANGED.findall(text):
                part = _value(whole) * _value(share) / 100
                up = way.lower() in ("plus", "+")
                found.append(
                    f"{whole} {'+' if up else '-'} {share}% = {_said(_value(whole) + (part if up else -part))}"
                )
            plain = re.sub(r"(?<=\d),(?=\d{3}\b)", "", _CHANGED.sub(" ", _OF.sub(" ", text)))
            for word, sign in _WORDS.items():
                plain = re.sub(word, sign, plain, flags=re.I)
            for m in _SUM.finditer(plain):
                shown = re.sub(r"\s+", " ", m[0]).strip()
                # No sums: "2024-12-25", "555-1234", "24/7". A sum has room around the sign, or holds * or +.
                if not re.search(r"\d\s*(?:\*\*?|\+)\s*[\d(]|[\d)]\s+[-/]\s+[\d(]", shown):
                    continue
                try:
                    shown = re.sub(r"\s*(\*\*|[*+])\s*", r" \1 ", shown)
                    found.append(
                        f"{shown.replace('**', '^')} = {_said(_work(ast.parse(shown, mode='eval').body))}"
                    )
                except (SyntaxError, ValueError, RecursionError):
                    continue
        except (InvalidOperation, DivisionByZero, Overflow):
            return found
    return list(dict.fromkeys(found))[:6]


def note(text: str) -> str:
    """What the model reads with the request. Empty when there is nothing to work out."""
    done = sums(text)
    if not done:
        return ""
    results = " and ".join(d.rpartition("= ")[2] for d in done)
    return (
        f"\n\n[VOID worked this out exactly: {'; '.join(done)}. Give the result in digits, as {results}, "
        "and do not spell it out in words.]"
    )
