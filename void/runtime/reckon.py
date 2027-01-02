"""Sums that V.O.I.D. works out itself. A language model guesses at arithmetic, and now and then it guesses wrong.

What stands plainly in the request is read from it: "17 percent of 2,340", "1234 * 56". Where the numbers are spread
over a text ("how many came through both gates together?") the model says which calculation it is, and only that. Either
way the result is handed to the model as a fact, and it answers in its own words.
"""

from __future__ import annotations

import ast
import json
import operator
import re
from collections.abc import Callable
from decimal import Decimal, DivisionByZero, InvalidOperation, Overflow, localcontext
from typing import Any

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
    # A result without an end, such as 3,847 / 3, is said with two digits behind the point.
    rounded = round(value, 6)
    if rounded != value:
        rounded = round(value, 2 if abs(value) >= 1 else 4)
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
    return _told(sums(text))


def _told(done: list[str]) -> str:
    if not done:
        return ""
    results = " and ".join(d.rpartition("= ")[2] for d in done)
    return (
        f"\n\n[VOID worked this out exactly: {'; '.join(done)}. Give the result in digits, as {results}, "
        "and do not spell it out in words.]"
    )


_ASKS = re.compile(
    r"\b(?:(?:al)?together|in\s+total|in\s+all|totals?|sum|adds?\s+up|combined|average|difference|left\s+over|remain(?:s|ing)?|"
    r"how\s+(?:much|many)\s+(?:\w+\s+){0,2}(?:more|less|fewer|left)|per\s+(?:person|head|hour|day|week|month|year|piece)|"
    r"split|each\s+(?:pay|pays|get|gets)|what\s+(?:share|percentage)|times\s+(?:more|as)|"
    r"how\s+much\s+(?:\w+\s+){1,5}(?:cost|costs|pay|earn|owe|save|spend))\b",
    re.I,
)
_KNOWN = frozenset(Decimal(n) for n in (24, 30, 52, 60, 100, 365, 1000, 3600))
"""Numbers that belong to a calculation without standing in the text, besides the small ones."""
FORM: dict[str, Any] = {
    "type": "object",
    "properties": {"calculations": {"type": "array", "items": {"type": "string"}, "maxItems": 4}},
    "required": ["calculations"],
}


def to_work_out(text: str) -> bool:
    """A question whose answer has to be calculated from numbers in the text."""
    # Where a question stands in a long text: at its beginning or at its end.
    asked = text if len(text) < 700 else text[:300] + "\n" + text[-300:]
    return bool(_ASKS.search(asked)) and len(set(re.findall(_NUMBER, text))) >= 2 and not sums(text)


def question(text: str) -> str:
    return (
        f"{text}\n\n---\nDo not answer yet. Which calculation gives the answer to my question above? Write it with "
        "digits, + - * / and brackets, and only with numbers that I gave, such as 120 + 45 or (900 - 300) / 4. Do not "
        "work it out. One calculation for each result that I ask for, and none when nothing has to be calculated."
    )


def worked_out(content: str, text: str) -> str:
    """The note with the results of the calculations the model named. Empty when there is none, or when one is not made
    of the numbers in the text or of the results before it.
    """
    try:
        named = [str(c) for c in json.loads(content)["calculations"]][:4]
    except (ValueError, KeyError, TypeError):
        return ""
    given = {_value(n) for n in re.findall(_NUMBER, text)}
    done: list[str] = []
    for calculation in named:
        if not calculation.strip():
            continue
        worked = _exactly(calculation, given)
        if worked is None:
            return ""
        shown, result = worked
        given |= {result, round(result, 2)}
        done.append(f"{shown} = {_said(result)}")
    return _told(list(dict.fromkeys(done)))


def _exactly(said: str, given: set[Decimal]) -> tuple[str, Decimal] | None:
    """A calculation as it is shown, and its result. None when it is none, or holds a number from nowhere."""
    plain = re.sub(r"(?<=\d),(?=\d{3}\b)", "", said.partition("=")[0])
    for sign, ours in {"\u00d7": "*", "\u00f7": "/", "\u2212": "-", "\u2013": "-"}.items():
        plain = plain.replace(sign, ours)
    plain = re.sub(r"\s*([-+*/])\s*", r" \1 ", plain.strip(" .$\u20ac\u00a3"))
    if (
        len(plain) > 200
        or not re.fullmatch(r"[\d\s.()+*/-]+", plain)
        or not re.search(r"[\d)] [-+*/] [\d(]", plain)
    ):
        return None
    used = [Decimal(n) for n in re.findall(r"\d+(?:\.\d+)?", plain)]
    if not any(n in given for n in used) or any(n not in given and n not in _KNOWN and n > 12 for n in used):
        return None
    try:
        with localcontext() as context:
            context.prec = 40
            shown = re.sub(r"\d+(?:\.\d+)?", lambda m: _said(Decimal(m[0])), plain)
            return shown, _work(ast.parse(plain, mode="eval").body)
    except (SyntaxError, ValueError, RecursionError, ArithmeticError):
        return None
