"""Local safeguards for messages written by the operator during takeover."""

import re
import unicodedata

from .dialogue import ABUSE, CONCESSION, contact_intent
from .privacy import clean, sensitive


class UnsafeReply(Exception):
    pass


# Keep financial topics, requests for credentials and external contact channels
# out of operator chat. The TMS alone can issue a payment link.
RESTRICTED = re.compile(
    rf"{ABUSE}|{CONCESSION}|"
    r"\b(?:pay\w*|paid|prepaid|cash|money|rupees?|price|cost|offer|off|free|cheaper|"
    r"credit|reimburse\w*|reduc\w*|rebate|compensation|guarantee\w*|promise\w*|"
    r"bank|card|pin|code|upi|qr|password|secret|account|phone|mobile|email|link|"
    r"paisa|paise|pese|rupaye|chh?oot|panam|thallubadi)\b|"
    r"पैस|रुपय|भुगतान|पेमेंट|गारंटी|वादा|कैश|लिंक|पिन|"
    r"பணம|பணத்|ரூபா|கட்டண|உத்தரவாத|லிங்க்|இணைப்பை|"
    r"[@:%/\\]|[a-z0-9]\.[a-z]|\d{5}"
)
OBFUSCATED = re.compile(
    r"refund|discount|cashback|moneyback|paise?wapas|paisa[wv]apas|"
    r"otp|upipin|password|https?|www|छूट|रिफंड|पैसेवापस|தள்ளுபடி|பணம்"
)


def checked_reply(text: str) -> str:
    normalized = clean(text)
    lower = normalized.casefold()
    compact = "".join(c for c in lower if unicodedata.category(c)[0] in "LMN")
    if (
        not 1 <= len(normalized) <= 400
        or not any(c.isalpha() for c in normalized)
        or any(unicodedata.category(c) == "Sc" for c in normalized)
        or contact_intent(normalized)
        or sensitive(normalized)
        or RESTRICTED.search(lower)
        or OBFUSCATED.search(compact)
    ):
        raise UnsafeReply()
    return normalized
