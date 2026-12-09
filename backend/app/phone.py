"""Phone normalization (E.164) and WhatsApp click-to-chat links.

A valid public number does NOT mean the number has WhatsApp — the UI says so explicitly.
"""

import re
from dataclasses import asdict, dataclass
from urllib.parse import quote

import phonenumbers
from phonenumbers import NumberParseException, PhoneNumberType

_SPLIT = re.compile(r"[;,/|]| or | lub |\n")

_TYPE_NAMES = {
    PhoneNumberType.MOBILE: "mobile",
    PhoneNumberType.FIXED_LINE: "fixed",
    PhoneNumberType.FIXED_LINE_OR_MOBILE: "fixed_or_mobile",
    PhoneNumberType.VOIP: "voip",
    PhoneNumberType.TOLL_FREE: "toll_free",
}


@dataclass(frozen=True)
class PhoneInfo:
    e164: str
    raw: str
    region: str | None
    type: str
    national: str

    def to_dict(self) -> dict:
        return asdict(self)


def _clean(raw: str) -> str:
    s = raw.strip()
    # "00355 69..." -> "+355 69..."
    if s.startswith("00"):
        s = "+" + s[2:]
    return s


def parse_phone(raw: str, default_region: str) -> PhoneInfo | None:
    """Parse one number; returns None when it is not a valid number."""
    if not raw or not raw.strip():
        return None
    candidate = _clean(raw)
    try:
        num = phonenumbers.parse(candidate, default_region)
    except NumberParseException:
        return None
    if not phonenumbers.is_valid_number(num):
        return None
    return PhoneInfo(
        e164=phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164),
        raw=raw.strip(),
        region=phonenumbers.region_code_for_number(num),
        type=_TYPE_NAMES.get(phonenumbers.number_type(num), "other"),
        national=phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.INTERNATIONAL),
    )


def parse_phones(raw_values: list[str], default_region: str) -> list[PhoneInfo]:
    """Parse a list of raw strings (each may contain several numbers). Deduplicates by E.164."""
    seen: dict[str, PhoneInfo] = {}
    for value in raw_values:
        if not value:
            continue
        for part in _SPLIT.split(value):
            info = parse_phone(part, default_region)
            if info and info.e164 not in seen:
                seen[info.e164] = info
    return list(seen.values())


def national_digits(e164: str) -> str:
    """National significant number digits, used to find a phone on a web page."""
    try:
        num = phonenumbers.parse(e164, None)
    except NumberParseException:
        return re.sub(r"\D", "", e164)
    return phonenumbers.national_significant_number(num)


def whatsapp_link(e164: str, message: str | None = None) -> str:
    """Official click-to-chat URL: https://wa.me/<digits>?text=<urlencoded>."""
    digits = re.sub(r"\D", "", e164)
    url = f"https://wa.me/{digits}"
    if message:
        url += "?text=" + quote(message, safe="")
    return url
