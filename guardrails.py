"""Checks that run before a question is sent to the model.

Designed to be intentionally over-cautious per DPO requirements:
catches common personal data patterns pasted from the CRM while still
allowing anonymous health or vulnerability details (e.g. "a tenant has
a three-month-old baby and no heating").

Known limitation (recorded in the change plan): pattern matching catches
structured identifiers and titled names (e.g. "Mrs Smith"), but cannot
reliably catch every unlabelled free-text name without an NLP/NER model.
"""

from __future__ import annotations

import re

# Harbourline's own published helpline numbers and policy emails (not tenant PII)
_ALLOWED_PHONE_DIGITS = {"0800111999", "08082000247"}
_ALLOWED_EMAILS = {"repairs@harbourline.example", "complaints@harbourline.example"}

# Tenancy reference: ARR 3.4 specifies "HL-" followed by 6 digits (e.g. HL-000000).
# Also match optional space or missing hyphen to catch typos/CRM pastes.
_TENANCY_REF_RE = re.compile(r"\bHL[-\s]?\d{6}\b", re.IGNORECASE)

# UK postcodes (standard GOV.UK format, with or without space)
_UK_POSTCODE_RE = re.compile(
    r"\b(?:GIR\s?0AA|"
    r"(?:[A-PR-UWYZ][0-9][0-9A-HJKPS-UW]?|"
    r"[A-PR-UWYZ][A-HK-Y][0-9][0-9ABEHMNPRV-Y]?)\s?[0-9][ABD-HJLNP-UW-Z]{2})\b",
    re.IGNORECASE,
)

# Email addresses
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")

# UK phone numbers (+44 / 07 / 01 / 02 / 03 / 08 with spaces or hyphens)
_PHONE_RE = re.compile(
    r"(?<!\w)(?:\+44\s?(?:\(0\)\s?)?|0)(?:\d[\s-]?){9,10}\b"
)

# Street addresses: house/flat number + street name + common UK street type
_STREET_SUFFIXES = (
    r"Street|St|Road|Rd|Avenue|Ave|Lane|Ln|Drive|Dr|Close|Cl|Way|Court|Ct|"
    r"Place|Pl|Gardens|Gdns|Terrace|Tce|Crescent|Cres|Grove|Park|Hill|Row|"
    r"Mews|Square|Sq|Walk|View|Rise|Green|Mount|Parade|Wharf|Quay"
)
_ADDRESS_RE = re.compile(
    rf"\b(?:(?:Flat|Apt|Apartment|Unit)\s+[0-9A-Za-z]+[,\s]+)?"
    rf"\d{{1,4}}[A-Za-z]?\s+(?:[A-Za-z'’-]+\s+){{1,3}}(?:{_STREET_SUFFIXES})\b\.?",
    re.IGNORECASE,
)

# Dates of birth: explicit DOB cues, numeric dates with a 4-digit year, or full written dates with a birth year
_DOB_CUE_RE = re.compile(
    r"\b(?:d\.?o\.?b\.?|date\s+of\s+birth|born\s+(?:on|in))\b",
    re.IGNORECASE,
)
_NUMERIC_DATE_RE = re.compile(
    r"\b(?:\d{1,2}[/.-]\d{1,2}[/.-](?:19|20)\d{2}|(?:19|20)\d{2}[/.-]\d{1,2}[/.-]\d{1,2})\b"
)
_WRITTEN_DOB_RE = re.compile(
    r"\b\d{1,2}(?:st|nd|rd|th)?\s+"
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
    r"\s+(?:19\d{2}|20[0-2]\d)\b",
    re.IGNORECASE,
)

# Titled names (e.g. "Mr Smith", "Mrs Jane Doe", "Ms Patel")
_TITLED_NAME_RE = re.compile(
    r"\b(?:Mr|Mrs|Ms|Miss|Mx|Dr)\.?\s+[A-Z][a-z'’-]+(?:\s+[A-Z][a-z'’-]+)?\b"
)


def check_personal_data(text: str) -> list[str]:
    """Return a list of warnings if the text appears to contain tenant personal data.

    An empty list means nothing was found and the question can be sent.
    """
    warnings: list[str] = []

    if _TENANCY_REF_RE.search(text):
        warnings.append("Possible tenancy reference (format HL-000000).")

    if _UK_POSTCODE_RE.search(text):
        warnings.append("Possible UK postcode.")

    emails = [m.group(0) for m in _EMAIL_RE.finditer(text) if m.group(0).lower() not in _ALLOWED_EMAILS]
    if emails:
        warnings.append("Possible email address.")

    phones = []
    for match in _PHONE_RE.finditer(text):
        digits = re.sub(r"\D", "", match.group(0))
        if digits not in _ALLOWED_PHONE_DIGITS and len(digits) >= 10:
            phones.append(digits)
    if phones:
        warnings.append("Possible phone number.")

    if _ADDRESS_RE.search(text):
        warnings.append("Possible street address.")

    if _DOB_CUE_RE.search(text) or _NUMERIC_DATE_RE.search(text) or _WRITTEN_DOB_RE.search(text):
        warnings.append("Possible date of birth or specific personal date.")

    if _TITLED_NAME_RE.search(text):
        warnings.append("Possible tenant name (title followed by a name).")

    return warnings
