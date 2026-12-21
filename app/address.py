"""Keep all address extraction local. Never send these fields to an intent model."""
import re

PIN = r"(?<!\d)\d{5,}(?!\d)"
MARK = r"(?:near(?:by)?|beside|opposite|opp\.?|next to|landmark|पास में|लैंडमार्क|அருகே)"
PREFIX = (r"^(?:actually\s+|sorry[, ]+)?(?:it is |(?:the |my |full |new |naya |sahi |correct |updated )*"
          r"address(?: is| hai)?[ :\-]+|(?:please )?(?:deliver|send) (?:it )?to |"
          r"(?:घर का |मेरा |सही )*पता(?: है)?[: ]+|(?:என் |புதிய |சரியான )*முகவரி[: ]+)")
LABEL = r"(?:\bpin\s*(?:code)?\b|postal code|zip|पिनकोड|पिन|பின்கோடு|அஞ்சல் குறியீடு)"


def extract(text: str, fields: dict, wanted: str | None, serviceable) -> tuple[dict, str | None]:
    out = fields.copy()
    # Preserve case, including apartment labels and local scripts.
    matches = re.findall(PIN, text)
    invalid = False
    if matches or re.search(LABEL, text, flags=re.I):
        out.pop("pincode", None)
        if len(matches) == 1 and re.fullmatch(r"[1-9]\d{5}", matches[0]):
            out["pincode"] = matches[0]
        else:
            invalid = True
    body = re.sub(rf"(?:{LABEL}[\s:=,-]*(?:is |hai )?)?{PIN}.*", "", text, flags=re.I)
    # Strip explanations, retaining "No. 3", "St. Mary's" and multiline fields.
    body = re.sub(r"^.*?(?:गलत है।|(?:wrong|missing|galat hai|missing tha|தவறு)\.\s+)",
                  "", body, flags=re.I)
    body = re.sub(PREFIX, "", body, flags=re.I).strip(" ,.")
    postfix = re.search(r"(?:^|[,;])\s*([^,;]+?)\s*(?:ke paas|ke pas|के पास|அருகில்)$", body, re.I)
    prefix = re.search(rf"(?:^|[ ,;]){MARK}[: ,\-]+(?:is |hai )?(.+)$", body, re.I)
    landmark = postfix or prefix
    if landmark:
        out["landmark"] = landmark[1].strip(" .,:")
        body = body[:landmark.start()].strip(" ,")
        if body.lower() in {"actually", "sorry", "new", "the", "my"}:
            body = ""
    if re.search(r"\d", body):
        out["line1"] = body
    elif wanted == "landmark" and not landmark and body and not matches:
        out["landmark"] = body
    if invalid:
        return out, "pin"
    if "pincode" in out and matches and not serviceable(out["pincode"]):
        out.pop("pincode")
        return out, "outside"
    for name, prompt in [("line1", "house"), ("landmark", "landmark"), ("pincode", "pin")]:
        if not out.get(name):
            return out, prompt
    return out, None
