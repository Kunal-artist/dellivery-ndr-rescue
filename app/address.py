"""Keep all address extraction local. Never send these fields to an intent model."""

import re

PIN = r"(?<!\d)\d{5,}(?!\d)"
MARK = r"(?:near(?:by)?|beside|opposite|opp\.?|next to|landmark|पास में|लैंडमार्क|அருகே)"
PREFIX = (
    r"^(?:actually\s+|sorry[, ]+)?(?:it is |(?:the |my |full |new |naya |sahi |correct |updated )*"
    r"address(?: is| hai| change)?[ ,:\-]+|(?:please )?(?:deliver|send) (?:it )?to |"
    r"(?:घर का |मेरा |सही )*पता(?: है)?[: ]+|(?:என் |புதிய |சரியான )*முகவரி[: ]+)"
)
LABEL = r"(?:\bpin\s*(?:code)?\b|postal code|zip|पिनकोड|पिन|பின்கோடு|அஞ்சல் குறியீடு)"


def extract(text: str, fields: dict, wanted: str | None, serviceable) -> tuple[dict, str | None]:
    out = fields.copy()
    if re.search(
        r"\bno (?:nearby )?landmark|(?:don'?t|do not) (?:have|know) (?:a |the )?landmark|"
        r"landmark (?:nahi|nhi|not available)|लैंडमार्क नहीं|அடையாளம் இல்லை",
        text,
        re.I,
    ) or (
        wanted == "landmark"
        and re.fullmatch(
            r"no idea|none|n/?a|i (?:do not|don'?t) know|pata nahi|पता नहीं|தெரியாது",
            text.strip(" .!"),
            re.I,
        )
    ):
        out.pop("landmark", None)
        return out, "landmark"
    # A unit-number correction must not discard the previously supplied street.
    unit = re.fullmatch(
        r"(?:(?:my|the|actually|sorry) )?(flat|house|apt|plot)(?: (?:number|no\.?))?"
        r"(?: is| should be| to)? ([a-z]?\d[\w/-]*)(?: instead)?[.!]?",
        text,
        re.I,
    )
    if unit and out.get("line1"):
        line, n = re.subn(
            rf"^({unit[1]}(?: (?:number|no\.?))? )[a-z]?\d[\w/-]*(?=,|\s|$)",
            lambda m: m[1] + unit[2],
            out["line1"],
            flags=re.I,
        )
        if n:
            out["line1"] = line
            text = ""
    text = re.sub(r"^(?:no|nahi|नहीं|இல்லை)[,!:]\s+", "", text, flags=re.I)
    # Normalise a split Indian PIN only in a PIN position. Never join house numbers.
    text = re.sub(
        rf"(^|{LABEL}[\s:=,-]+|,\s*)([1-9]\d{{2}})[ -](\d{{3}})(?!\d)", r"\1\2\3", text, flags=re.I
    )
    # Preserve case, including apartment labels and local scripts.
    matches = re.findall(PIN, text)
    invalid = False
    if matches or re.search(LABEL, text, flags=re.I):
        out.pop("pincode", None)
        if len(matches) == 1 and re.fullmatch(r"[1-9]\d{5}", matches[0]):
            out["pincode"] = matches[0]
        else:
            invalid = True
    # The landmark can follow the PIN. Keep the rest if it starts a new field.
    body = re.sub(
        rf"(?:{LABEL}[\s:=,-]*(?:is |hai )?)?{PIN}(?:\s*(?:hai|है|is))?", "", text, flags=re.I
    )
    # Never replace a known house with a short PIN supplied as a correction.
    if invalid or (wanted in ("pin", "outside") and re.fullmatch(r"\d{1,4}", body)):
        body = re.sub(rf"{LABEL}[\s:=,-]*(?:is |hai )?\d{{1,4}}\b", "", body, flags=re.I)
        if re.fullmatch(r"\d{1,4}", body):
            return out, "pin"
    body = re.sub(r",\s*,", ",", body)
    # Strip explanations, retaining "No. 3", "St. Mary's" and multiline fields.
    body = re.sub(
        r"^.*?(?:गलत है।|(?:wrong|missing|galat hai|missing tha|தவறு)\.\s+)", "", body, flags=re.I
    )
    body = re.sub(PREFIX, "", body, flags=re.I).strip(" ,.")
    postfix = re.search(r"(?:^|[,;])\s*([^,;]+?)\s*(?:ke paas|ke pas|के पास|அருகில்)$", body, re.I)
    prefix = re.search(rf"(?:^|[ ,;]){MARK}[: ,\-]+(?:is |hai )?(.+)$", body, re.I)
    landmark = postfix or prefix
    if landmark:
        out["landmark"] = landmark[1].strip(" .,:")
        body = body[: landmark.start()].strip(" ,")
        if body.lower() in {"actually", "sorry", "new", "the", "my"}:
            body = ""
    if (
        wanted == "landmark"
        and not landmark
        and body
        and not matches
        and not re.search(r"\b(?:flat|house|plot|apt)\b", body, re.I)
    ):
        out["landmark"] = body
    elif re.search(r"\d", body):
        out["line1"] = body
    if invalid:
        return out, "pin"
    if "pincode" in out and matches and not serviceable(out["pincode"]):
        out.pop("pincode")
        return out, "outside"
    for name, prompt in [("line1", "house"), ("landmark", "landmark"), ("pincode", "pin")]:
        if not out.get(name):
            return out, prompt
    return out, None
