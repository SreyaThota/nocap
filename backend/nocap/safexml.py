"""The one place where uploaded XML is parsed.

Uploads are untrusted. defusedxml refuses DTDs, entity declarations and external references, which
closes the entity-expansion ("billion laughs") and external-entity tricks. An invoice never needs any
of them, so refusing is safe. Every module that reads uploaded XML goes through `parse`, so the
settings can't drift apart.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

# defusedxml ships no type information; the approved dependency list has no stubs package for it.
from defusedxml import DefusedXmlException  # type: ignore[import-untyped]
from defusedxml.ElementTree import fromstring  # type: ignore[import-untyped]

__all__ = ["DefusedXmlException", "ParseError", "parse"]

ParseError = ET.ParseError


def parse(data: bytes) -> ET.Element:
    """Root element of `data`. Raises DefusedXmlException (unsafe) or ParseError (not well-formed)."""
    # forbid_dtd: an invoice never needs a DTD, and refusing it closes the door before entities.
    root: ET.Element = fromstring(data, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    return root
