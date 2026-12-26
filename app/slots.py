"""Resolve future dates using the conversation's injected local clock."""

import re
from datetime import date, datetime, timedelta

TAMIL_WEEKDAYS = (
    r"thinga+l|thinka+l",
    r"sevva+y|chevva+i",
    r"budha+n|putha+n",
    r"viya+zha+n",
    r"velli",
    r"sani",
    r"nya+yi+ru|gnayiru",
)
DAYS = tuple(
    rf"{weekday}|(?:{roman})(?:k?kizhamai)?"
    for weekday, roman in zip(
        (
            r"mon(?:day)?|somvar|सोमवार|திங்கள்|திங்கட்கிழமை",
            r"tue(?:sday)?|mangalvar|मंगलवार|செவ்வாய்(?:க்கிழமை)?",
            r"wed(?:nesday)?|budhvar|बुधवार|புதன்(?:கிழமை)?",
            r"thu(?:rsday)?|guruwar|गुरुवार|வியாழன்|வியாழக்கிழமை",
            r"fri(?:day)?|shukravar|शुक्रवार|வெள்ளி(?:க்கிழமை)?",
            r"sat(?:urday)?|shanivar|शनिवार|சனி(?:க்கிழமை)?",
            r"sun(?:day)?|ravivar|रविवार|ஞாயிறு|ஞாயிற்றுக்கிழமை",
        ),
        TAMIL_WEEKDAYS,
        strict=True,
    )
)
SLOTS = {
    "morning": r"morning|mornin|mrng|mrnng|moring|mornng|morng|subah|subha|subh|savera|सुबह|सवेरे|காலை(?:யில்|க்கு)?|kaalai|before lunch",
    "afternoon": r"afternoon|aftrnoon|aftnoon|aftrnun|aftrnon|noon|dopahar|dopehar|dupehar|dophar|dopher|दोपहर|madhiya+m|mathiya+m|மதியம்|மதியத்தில்",
    "evening": (
        r"evening|evning|evenin|evng|eve|sha+m|शाम|सायं|ma+lai|மாலை(?:யில்|க்கு)?|சாயங்காலம்|சாயந்திரம்|saayankalam|saayanga+lam|after (?:work|office)|"
        r"(?:office|kaam|work)(?: se (?:lautne|aane))? ke baad|(?:काम|दफ्तर|ऑफिस)(?: से (?:लौटने|आने))? के बाद|"
        r"வேலை முடிந்(?:து பிறகு|த பிறகு|ததும்)|(?:once|when) (?:my |the )?(?:work )?shift is over"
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


UNAVAILABLE = re.compile(
    r"\b(?:impossible|not a (?:good|suitable|convenient) time|occupied|skip|abroad|"
    r"away (?:all day|from home|on|for)|leaving (?:town|the city)|out of (?:the )?country|"
    r"on (?:a |the )?(?:holiday|vacation|flight|train|trip|bus|plane)|"
    r"(?:at|in) (?:a |the )?(?:hospital|meeting|class|exam|conference|school|airport)|"
    r"busy|travell?ing|nobody|no ?one(?:'s)? (?:will|is|going|can|at|home|there|around)|"
    r"(?:slot |time )?is out|isn'?t (?:possible|good|convenient|available|suitable)|out of (?:station|the city)|ghar (?:kha+li|band)|"
    r"(?:shehe?r|shahar|city|ghar) se ba+har|"
    r"koi (?:bhi )?(?:lene wala |ghar (?:pe |par )?)?(?:nahi|nhi))\b|"
    r"घर खाली|शहर से बाहर|कोई.{0,24}नहीं (?:मिल|हो|रहे)|யாரும்.{0,25}(?:இல்லை|மாட்ட)|"
    r"\b(?:not (?:going to )?(?:be |at )?(?:there|home|available|around|in|free|possible|good|feasible|suitable|convenient|okay|ok|working|at home)|"
    r"unavailable|won'?t|can'?t|cannot|don'?t come|doesn'?t work|does not work|is bad|"
    r"(?:be|am|at|in) (?:the )?(?:office|work|out|away)|out of town|"
    r"office (?:mein|me|mai|pe|se) (?:hu|hun|hoon|rahunga|rahungi|hunga|hungi)|"
    r"ghar (?:pe|par|mein) (?:nahi|nhi)|venam|vendam)\b|"
    r"(?:घर (?:पर|पे|में) )?(?:नहीं|नही) (?:हूँ|हूं|रहूंगा|रहूँगा|रहूँगी|हो पाएगा)|"
    r"मत (?:आ|भेज)|வேண்டாம்|வராத|முடியாது|வீட்டில் இல்லை|மாட்டேன்"
)
CLAUSE = re.compile(r"[,;।]|\.\s+|\b(?:but|instead try|lekin|magar)\b|लेकिन|ஆனால்")


def availability(text: str) -> tuple[str, str | None]:
    """Return usable timing and, for a declined period, its day without the slot.

    Only share a day across clauses if the objection names a period. Declining
    an entire day cannot imply permission for another time on that day.
    """
    accepted, rejected, days = [], set(), []
    # An explicit replacement discards just the superseded period. A day
    # written before it still qualifies the replacement in the same clause.
    text = re.sub(
        rf"{token(PERIOD)}\s+(?:ki jagah|की जगह|को छोड़कर|பதிலாக)\s+(?={token(PERIOD)})", " ", text
    )
    text = re.sub(
        rf"({token(PERIOD)})\s+(?:rather than|instead of|in place of)\s+(?:the )?(?:{token(DAY)}\s+)?{token(PERIOD)}",
        r"\1",
        text,
    )
    # A negative particle can separate two periods without punctuation.
    text = re.sub(rf"(வேண்டாம்|vendam|venam)\s+(?={token(PERIOD)})", r"\1, ", text)
    for clause in CLAUSE.split(text):
        periods = {k for k, pattern in SLOTS.items() if re.search(token(pattern), clause)}
        if not UNAVAILABLE.search(clause):
            accepted.append(clause)
            continue
        if not periods:
            # An objection to a day or clock without a period cannot be scoped.
            return text, None
        rejected.update(periods)
        days.extend(re.findall(token(DAY), clause))
    if not rejected:
        return text, None
    remaining = " ".join(accepted)
    requested = {k for k, pattern in SLOTS.items() if re.search(token(pattern), remaining)}
    day = " ".join(days)
    if not requested or requested & rejected:
        return "", day
    if not re.search(token(DAY), remaining) and not re.search(r"\d", remaining):
        remaining += " " + day
    return remaining, None


WINDOW = re.compile(
    r"\b(?:only )?(?:from|between) (\d{1,2})(?:\s*([ap])\.?m\.?)?\s+"
    r"(?:to|and|until) (\d{1,2})\s*([ap])\.?m\b"
)


def delivery_window(text: str) -> tuple[str, bool]:
    """Offer a full period only when the complete interval fits within it."""
    match = WINDOW.search(text)
    if not match or re.search(r"\b(?:not|except|avoid|no|or|before|after|by|exactly)\b", text):
        return text, False
    remaining = text[: match.start()] + " " + text[match.end() :]
    if CLOCK.search(remaining) or re.search(token(PERIOD), remaining):
        return text, False
    start, ampm, end, suffix = match.groups()
    if not (1 <= int(start) <= 12 and 1 <= int(end) <= 12):
        return text, False
    first = int(start) % 12 + (12 if (ampm or suffix) == "p" else 0)
    last = int(end) % 12 + (12 if suffix == "p" else 0)
    if any(lo <= first < last <= hi for lo, hi in ((8, 12), (12, 17), (17, 21))):
        # Keep a clock for the existing same-day cutoff and conflict checks.
        return remaining + f" {first}:00", True
    return text, False


def home_from(text: str) -> str | None:
    """The customer may accept a broader slot, provided we disclose the gap."""
    match = re.search(rf"\b(?:home|available|free|there) (?:only )?from {CLOCK.pattern}", text)
    if (
        not match
        or len(CLOCK.findall(text)) != 1
        or re.search(r"\b(?:until|before|after|to|exactly|sharp|between)\b", text)
    ):
        return None
    hour, minute, suffix = match.groups()
    if (suffix and not 1 <= int(hour) <= 12) or int(minute or 0) >= 60:
        return None
    hour = int(hour) % 12 + (12 if suffix == "p" else 0) if suffix else int(hour)
    return f"{hour:02}:{int(minute or 0):02}"


def parse(text: str, now: datetime, draft_date: str | None = None) -> dict:
    today = now.date()
    dates, slots = set(), set()
    text = remove_rejected(text)
    if text is None:
        return {"error": "choose"}
    if re.search(r"\bnext " + token("|".join((*DAYS, "month", "year", "weekend"))), text):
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
    if re.search(
        r"\b(?:(?:before|by|until|after|at) (?:sunrise|sunset|dawn|dusk|daybreak|midday)|half past|quarter (?:past|to)|midnight|(?:exactly |before |after |by |until |at )noon|noon sharp|"
        r"(?:between|from|at|by|before|after|until) (?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve))\b",
        text,
    ):
        return {"error": "choose"}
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
