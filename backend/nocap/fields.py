"""Reading single values out of invoice XML, shared by the UBL and CII parsers.

A `Fields` object remembers which BTs were present but unreadable, so the parser never has to
guess: a missing element gives None, a present-but-broken value gives None plus its BT in
`unreadable`. Value formats are the XML Schema ones (xs:decimal, xs:date, xs:boolean).
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import date
from decimal import Decimal

# xs:decimal: optional sign, digits, optional fraction. No exponent, no NaN/Infinity (Decimal() would
# accept those), no thousands separator, no decimal comma.
_DECIMAL = re.compile(r"[+-]?(\d+(\.\d*)?|\.\d+)")
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")  # xs:date without time zone (UBL)
_CII_DATE = re.compile(r"\d{8}")  # udt:DateTimeString format 102 (CII)
_BOOLEAN = {"true": True, "1": True, "false": False, "0": False}  # xs:boolean


def text(element: ET.Element | None) -> str | None:
    """Stripped text, or None for a missing or empty element."""
    if element is None or element.text is None:
        return None
    return element.text.strip() or None


class Fields:
    def __init__(self) -> None:
        self._unreadable: list[str] = []

    @property
    def unreadable(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(self._unreadable))  # first occurrence order, no repeats

    def decimal(self, element: ET.Element | None, bt: str) -> Decimal | None:
        value = text(element)
        if value is None:
            return None
        if not _DECIMAL.fullmatch(value):
            self._unreadable.append(bt)
            return None
        return Decimal(value)

    def iso_date(self, element: ET.Element | None, bt: str) -> date | None:
        return self._date(text(element), bt)

    def cii_date(self, element: ET.Element | None, bt: str) -> date | None:
        """udt:DateTimeString. EN 16931 allows only format 102 (YYYYMMDD); anything else is unreadable."""
        value = text(element)
        if value is None:
            return None
        assert element is not None  # text() returned a value
        if element.get("format") != "102" or not _CII_DATE.fullmatch(value):
            self._unreadable.append(bt)
            return None
        return self._date(f"{value[:4]}-{value[4:6]}-{value[6:]}", bt)

    def boolean(self, element: ET.Element | None, bt: str) -> bool | None:
        value = text(element)
        if value is None:
            return None
        if value not in _BOOLEAN:
            self._unreadable.append(bt)
            return None
        return _BOOLEAN[value]

    def _date(self, value: str | None, bt: str) -> date | None:
        if value is None:
            return None
        try:
            # fullmatch first: date.fromisoformat would also accept 20160404 and 2016-W14-1.
            if _ISO_DATE.fullmatch(value):
                return date.fromisoformat(value)
        except ValueError:  # e.g. 2016-02-30
            pass
        self._unreadable.append(bt)
        return None
