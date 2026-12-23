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


# Conservative pilot zones observed in the 2,000 NDRs. A serviceable PIN
# alone does not authorize a reroute to a different city.
ZONES = {
    "400": ("mumbai", "bombay", "मुंबई", "மும்பை"),
    "110": ("delhi", "new delhi", "dilli", "दिल्ली", "டெல்லி"),
    "560": ("bengaluru", "bangalore", "बेंगलुरु", "பெங்களூரு"),
    "411": ("pune", "पुणे", "புனே"),
    "500": ("hyderabad", "हैदराबाद", "ஹைதராபாத்"),
    "600": ("chennai", "madras", "चेन्नई", "சென்னை"),
    "641": ("coimbatore", "kovai", "कोयंबटूर", "கோயம்புத்தூர்"),
    "800": ("patna", "पटना", "பாட்னா"),
    "226": ("lucknow", "लखनऊ", "லக்னோ"),
    "302": ("jaipur", "जयपुर", "ஜெய்ப்பூர்"),
}
CITY = {alias: zone for zone, names in ZONES.items() for alias in names}
MENTION = re.compile(
    r"(?<!\w)(?:" + "|".join(sorted(CITY, key=len, reverse=True)) + r")(?!\w)", re.I
)


def needs_review(ndr, fields, text=""):
    source = ndr.get("address") or {}
    zone = CITY.get((source.get("city") or "").strip().lower())
    if not zone or (source.get("pincode") and str(source["pincode"])[:3] != zone):
        return True
    if fields.get("pincode") and fields["pincode"][:3] != zone:
        return True
    mentions = " ".join((text, fields.get("line1", ""), fields.get("landmark", "")))
    return any(CITY[m[0].lower()] != zone for m in MENTION.finditer(mentions))


UNIT = r"(?:flat|house|apt|apartment|plot|unit|door|no\.?|फ्लैट|मकान|வீடு)"
NUMBER = r"[a-z]?\d[\w/-]*"
UNIT_LABEL = rf"{UNIT}(?: (?:number|no\.?|num|नंबर|எண்))?"
EXISTING = re.compile(rf"^(?:{UNIT_LABEL}[ :#-]+)?(?P<number>{NUMBER})(?=,|\s|$)", re.I)
CHANGE = re.compile(
    rf"(?:(?:actually|oops|sorry|please|pls|wrong|the|my|correct|update|change|use|new|is|it'?s|to|instead|number|should|be|{UNIT_LABEL})[,: ]+){{0,14}}"
    rf"(?:(?P<old>{NUMBER}) (?:to|should be|is wrong[,]? use) (?:{UNIT_LABEL} )?)?"
    rf"(?P<new>{NUMBER})(?: instead| please| hai| है)?",
    re.I,
)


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
    # Merge unit-only edits after isolating PIN and landmark. A conflicting
    # previous number or an unparseable instruction cannot replace a street.
    if fields.get("line1") and body:
        change = CHANGE.fullmatch(body)
        labelled = re.search(rf"(?<!\w){UNIT_LABEL}(?!\w)", body, re.I)
        if change and (labelled or change["old"]):
            existing = EXISTING.match(fields["line1"])
            if not existing or (
                change["old"] and existing["number"].lower() != change["old"].lower()
            ):
                return {}, "review"
            start, end = existing.span("number")
            out["line1"] = fields["line1"][:start] + change["new"] + fields["line1"][end:]
            body = ""
        elif re.search(r"\d", body) and (
            re.match(
                r"^(?:actually|sorry|please|wrong|use|change|update|correct|oops)\b", body, re.I
            )
            or (wanted != "landmark" and re.fullmatch(NUMBER, body, re.I))
        ):
            return {}, "review"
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
