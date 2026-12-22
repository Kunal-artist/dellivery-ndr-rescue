"""Resolve future dates using the conversation's injected local clock."""

import re
from datetime import date, datetime, timedelta

DAYS = (
    r"mon(?:day)?|somvar|सोमवार|திங்கள்",
    r"tue(?:sday)?|mangalvar|मंगलवार|செவ்வாய்",
    r"wed(?:nesday)?|budhvar|बुधवार|புதன்",
    r"thu(?:rsday)?|guruwar|गुरुवार|வியாழன்",
    r"fri(?:day)?|shukravar|शुक्रवार|வெள்ளி",
    r"sat(?:urday)?|shanivar|शनिवार|சனிக்கிழமை",
    r"sun(?:day)?|ravivar|रविवार|ஞாயிறு",
)
SLOTS = {
    "morning": r"morning|mornin|mrng|mrnng|moring|subah|subha|subh|savera|सुबह|सवेरे|காலை|kaalai|before lunch",
    "afternoon": r"afternoon|aftrnoon|aftnoon|aftrnun|aftrnon|noon|dopahar|dopehar|dupehar|dophar|dopher|दोपहर|மதியம்|மதியத்தில்",
    "evening": (
        r"evening|evning|evenin|evng|eve|sha+m|शाम|सायं|மாலை|சாயங்காலம்|சாயந்திரம்|saayankalam|saayanga+lam|after (?:work|office)|"
        r"(?:office|kaam) ke baad|काम के बाद|வேலை முடிந்(?:து பிறகு|ததும்)"
    ),
}
TOMORROW = r"tom{1,2}or{1,2}ow?|tom{1,2}or{1,2}w|tmr+w?|tmw|tmro|tomrw|2moro"
RELATIVE = {
    3: r"narso+n?|नरसों",
    2: rf"(?:the )?day after (?:{TOMORROW})|pa?rso+n?|परसों?|நாளை\s*மறுநாள்|naalai marunaal",
    1: rf"{TOMORROW}|kal|kl|कल|நாளை(?:க்கு)?|naalai|na?ala?iku",
    0: r"today|aaj|आज|இன்று|inniku",
    -1: r"yesterday|last week|next week|अगले हफ्ते|அடுத்த வாரம்",
}


def token(pattern):
    return rf"(?<!\w)(?:{pattern})(?!\w)"


DAY = "|".join((*RELATIVE.values(), *DAYS))
PERIOD = "|".join(SLOTS.values())
NEGATED = r"(?:(?:not|except|avoid|no) (?:on |in the )?{value}|{value} (?:nahi|nhi|नहीं|வேண்டாம்))"


def remove_rejected(text):
    """An alternative must replace the rejected dimension before draft reuse."""
    for dimension in (DAY, PERIOD):
        cleaned, count = re.subn(NEGATED.format(value=token(dimension)), " ", text)
        if count and not re.search(token(dimension), cleaned):
            return None
        text = cleaned
    return text


CLOCK = re.compile(r"(?<![\w:])(\d{1,2})(?::(\d\d))?(?:\s*([ap])\.?m\.?|(?<=:\d\d))(?!\w)")
OFFSET = re.compile(r"\b(?:in|after) (\d{1,3}|one|two|three) days?\b")


def parse(text: str, now: datetime, draft_date: str | None = None) -> dict:
    today = now.date()
    dates, slots = set(), set()
    text = remove_rejected(text)
    if text is None:
        return {"error": "choose"}
    if re.search(r"\bnext " + token("|".join(DAYS)), text):
        return {"error": "invalid"}
    for pattern, fmt in [(r"\d{4}-\d\d?-\d\d?", "%Y-%m-%d"), (r"\d\d?/\d\d?/\d{4}", "%d/%m/%Y")]:
        for part in re.findall(token(pattern), text):
            try:
                dates.add(datetime.strptime(part, fmt).date())
            except ValueError:
                return {"error": "invalid"}
        text = re.sub(token(pattern), " ", text)
    for offset, expr in RELATIVE.items():
        if re.search(token(expr), text):
            dates.add(today + timedelta(days=offset))
            text = re.sub(token(expr), " ", text)
    for i, expr in enumerate(DAYS):
        if re.search(token(expr), text):
            dates.add(today + timedelta(days=(i - today.weekday()) % 7))
    for n in OFFSET.findall(text):
        days = int(n) if n.isdecimal() else {"one": 1, "two": 2, "three": 3}[n]
        dates.add(today + timedelta(days=days))
    text = OFFSET.sub(" ", text)

    # The TMS accepts periods only. Never fall back to a prior slot when the
    # customer supplies a range, an ambiguous hour or an exact-time constraint.
    requested = list(CLOCK.finditer(text))
    if requested and re.search(
        rf"(?:\b(?:not|except|avoid|no) (?:at )?{CLOCK.pattern}|"
        rf"{CLOCK.pattern} (?:nahi|nhi|नहीं|வேண்டாம்))",
        text,
    ):
        return {"error": "choose"}
    if len(requested) > 1 or (
        requested
        and re.search(
            r"\b(?:before|after|until|by|only|exactly|sharp|between)\b|\d\s*[-–]\s*\d", text
        )
    ):
        return {"error": "choose"}
    if requested:
        hour, minute, suffix = requested[0].groups()
        if (suffix and not 1 <= int(hour) <= 12) or int(minute or 0) >= 60:
            return {"error": "invalid"}
        hour = int(hour) % 12 + (12 if suffix == "p" else 0) if suffix else int(hour)
        if not 8 <= hour < 21:
            return {"error": "invalid"}
        slots.add("morning" if hour < 12 else "afternoon" if hour < 17 else "evening")
        text = CLOCK.sub(" ", text)
    if (dates or draft_date or requested) and re.search(r"\d", text):
        return {"error": "choose"}
    for key, expr in SLOTS.items():
        if re.search(token(expr), text):
            slots.add(key)
    if len(slots) > 1 or len(dates) > 1:
        return {"error": "choose"}
    same_day = today in dates or (not dates and draft_date == today.isoformat())
    if requested and same_day and (hour, int(minute or 0)) <= (now.hour, now.minute):
        return {"error": "invalid"}
    result = {}
    if dates:
        result["date"] = dates.pop().isoformat()
    if slots:
        result["slot"] = slots.pop()
    return result


def available(fields: dict, now: datetime) -> bool:
    if not fields.get("date"):
        return True
    d = date.fromisoformat(fields["date"])
    if d.weekday() == 6 or not 0 <= (d - now.date()).days <= 3:
        return False
    # Conservative same-day slot cutoffs, pending live dispatch contract.
    end_hour = {"morning": 12, "afternoon": 17, "evening": 21}.get(fields.get("slot"), 21)
    return d != now.date() or now.hour < end_hour
