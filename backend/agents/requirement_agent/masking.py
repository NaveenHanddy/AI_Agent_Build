"""Mask secrets and personal data before text goes to a model (docs/SECURITY.md, AR-08).

Each distinct value becomes a numbered placeholder such as [EMAIL_1]. The original values
are never stored: callers keep only the masked text and the counts per category.
"""
import re
from dataclasses import dataclass, field

_PRIVATE_KEY = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?-----END [A-Z0-9 ]*PRIVATE KEY-----", re.DOTALL
)
_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}")
_BEARER = re.compile(r"(?i)(\bbearer\s+)([A-Za-z0-9._~+/=-]{8,})")
_KNOWN_KEYS = re.compile(
    r"\b(?:sk-[A-Za-z0-9_-]{16,}"  # OpenAI and similar
    r"|AKIA[0-9A-Z]{16}"  # AWS access key id
    r"|gh[pousr]_[A-Za-z0-9]{20,}"  # GitHub
    r"|xox[abprs]-[A-Za-z0-9-]{10,}"  # Slack
    r"|AIza[0-9A-Za-z_-]{35})"  # Google
)
_LABELLED_SECRET = re.compile(
    r"(?i)(\b(?:password|passwd|pwd|passcode|secret|client[_ -]?secret|api[_ -]?key|"
    r"access[_ -]?key|access[_ -]?token|auth[_ -]?token|token)\b\s*[:=]\s*)"
    r"([\"']?)([^\s\"',;]{6,})\2"
)
_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_CARD = re.compile(r"(?<![\w-])(?:\d[ -]?){12,18}\d(?![\w-])")
# Not part of a longer run of digits (an order number, say): no digit right before or after,
# even across one separator.
_PHONE = re.compile(
    r"(?<![\w+])(?<!\d[\s.-])(?:\+\d{1,3}[\s.-]?)?\(?\d{2,4}\)?[\s.-]?\d{3,4}[\s.-]?\d{3,5}"
    r"(?!\w)(?![\s.-]\d)"
)
_PLACEHOLDER = re.compile(r"^\[[A-Z_]+_\d+\]$")


@dataclass
class MaskResult:
    text: str
    counts: dict[str, int] = field(default_factory=dict)


class _Masker:
    def __init__(self) -> None:
        self._placeholders: dict[tuple[str, str], str] = {}
        self.counts: dict[str, int] = {}

    def placeholder(self, category: str, value: str) -> str:
        key = (category, value)
        if key not in self._placeholders:
            self.counts[category] = self.counts.get(category, 0) + 1
            self._placeholders[key] = f"[{category}_{self.counts[category]}]"
        return self._placeholders[key]


def _luhn_ok(digits: str) -> bool:
    total = 0
    for index, char in enumerate(reversed(digits)):
        n = int(char)
        if index % 2 == 1:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
    return total % 10 == 0


def _looks_secret(value: str) -> bool:
    if _PLACEHOLDER.match(value):
        return False  # Already masked by an earlier pattern.
    # "Password: minimum 8 characters" is a requirement, not a password.
    return any(c.isdigit() for c in value) or any(not c.isalnum() for c in value)


def mask(text: str) -> MaskResult:
    m = _Masker()

    text = _PRIVATE_KEY.sub(lambda x: m.placeholder("PRIVATE_KEY", x.group(0)), text)
    text = _JWT.sub(lambda x: m.placeholder("TOKEN", x.group(0)), text)
    text = _BEARER.sub(lambda x: x.group(1) + m.placeholder("TOKEN", x.group(2)), text)
    text = _KNOWN_KEYS.sub(lambda x: m.placeholder("SECRET", x.group(0)), text)
    text = _LABELLED_SECRET.sub(
        lambda x: x.group(1) + m.placeholder("SECRET", x.group(3)) if _looks_secret(x.group(3)) else x.group(0),
        text,
    )
    text = _EMAIL.sub(lambda x: m.placeholder("EMAIL", x.group(0)), text)

    def card(match: re.Match) -> str:
        digits = re.sub(r"\D", "", match.group(0))
        if 13 <= len(digits) <= 19 and _luhn_ok(digits):
            return m.placeholder("CARD", digits)
        return match.group(0)

    text = _CARD.sub(card, text)

    def phone(match: re.Match) -> str:
        digits = re.sub(r"\D", "", match.group(0))
        if 9 <= len(digits) <= 15:
            return m.placeholder("PHONE", digits)
        return match.group(0)

    text = _PHONE.sub(phone, text)
    return MaskResult(text=text, counts=dict(m.counts))
