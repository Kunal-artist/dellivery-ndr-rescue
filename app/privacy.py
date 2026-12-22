"""Private turns stay local. Do not infer delivery details from secrets or handles."""

import re
import unicodedata


def clean(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).replace("’", "'")
    return " ".join(
        "".join(
            str(unicodedata.decimal(c)) if c.isdecimal() else c
            for c in text
            if unicodedata.category(c) != "Cf"
        ).split()
    )


# Apply to normalized text before PIN checks, landmark extraction or model routing.
# A bare postal PIN is valid delivery data. A bank or UPI PIN never is.
SENSITIVE = re.compile(
    r"\b(?:o[. -]?t[. -]?p|one[ -]?time (?:password|code)|pass(?:word|code)|"
    r"verification code|cvv|cvc|upi (?:id|pin)|(?:card|bank|atm) pin|vpa|"
    r"(?:card|account) (?:number|no)|aadh?aar|pan card)\b|"
    r"ओटीपी|पासवर्ड|आधार नंबर|ஓடிபி|கடவுச்சொல்|"
    r"[\w.+-]+@[\w.-]+",
    re.I,
)

PHONE = re.compile(r"(?<!\d)(?:\d[ ().+-]*){9,}\d(?!\d)")


def sensitive(text: str) -> bool:
    if SENSITIVE.search(text):
        return True
    # Do not concatenate an ISO calendar date and the hour into a phone.
    without_dates = re.sub(
        r"\b\d{4}-\d\d?-\d\d?(?=\s+\d\d?(?:[:.]|\s*[ap]m))", " ", text, flags=re.I
    )
    return bool(PHONE.search(without_dates))


# Catch identifiers made entirely of valid shipping words, e.g. a name like
# "May Day", including when a different recipient writes on the buyer's phone.
IDENTIFYING = re.compile(
    r"\b(?:name|naam|recipient is|e[ -]?mail|mail me|dot (?:com|in|org)|"
    r"awb|(?:order|shipment|tracking|customer|payment) (?:id|reference)|"
    r"apartments?|society|avenue|boulevard|contact me at|reach me (?:on|at))\b|"
    r"\b(?:(?:zero|one|two|three|four|five|six|seven|eight|nine)[ ,-]+){3}|"
    r"नाम|नंबर|नम्बर|फ़?ोन|मोबाइल|ईमेल|பெயர்|எண்|மொபைல்|மின்னஞ்சல்|"
    r"\b(?:i am|i'm|this is|it's) [a-z]+ [a-z]+(?: (?:here|from)\b|[,.!?]|$)",
    re.I,
)
