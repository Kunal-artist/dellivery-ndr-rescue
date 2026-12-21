"""Resolve future dates using the conversation's injected local clock."""
import re
from datetime import date, datetime, timedelta

DAYS = (
    r"mon(?:day)?|somvar|सोमवार|திங்கள்", r"tue(?:sday)?|mangalvar|मंगलवार|செவ்வாய்",
    r"wed(?:nesday)?|budhvar|बुधवार|புதன்", r"thu(?:rsday)?|guruwar|गुरुवार|வியாழன்",
    r"fri(?:day)?|shukravar|शुक्रवार|வெள்ளி", r"sat(?:urday)?|shanivar|शनिवार|சனிக்கிழமை",
    r"sun(?:day)?|ravivar|रविवार|ஞாயிறு",
)
SLOTS = {
    "morning": r"morning|subah|subha|savera|सुबह|सवेरे|காலை|kaalai",
    "afternoon": r"afternoon|noon|dopahar|dopehar|dupehar|dophar|दोपहर|மதியம்|மதியத்தில்",
    "evening": r"evening|sha+m|शाम|மாலை|saayankalam",
}
RELATIVE = {
    2: r"(?:the )?day after tomorrow|parso+n?|परसों?|नरसों|நாளை\s*மறுநாள்|naalai marunaal",
    1: r"tomorrow|tmrw|tmr|tomorow|kal|kl|कल|நாளை|naalai",
    0: r"today|aaj|आज|இன்று|inniku",
    -1: r"yesterday|last week|next week|अगले हफ्ते|அடுத்த வாரம்",
}


def token(pattern):
    return rf"(?<!\w)(?:{pattern})(?!\w)"


def parse(text: str, now: datetime) -> dict:
    today = now.date()
    dates, slots = set(), set()
    for pattern, fmt in [(r"\d{4}-\d\d?-\d\d?", "%Y-%m-%d"),
                         (r"\d\d?/\d\d?/\d{4}", "%d/%m/%Y")]:
        for part in re.findall(token(pattern), text):
            try:
                dates.add(datetime.strptime(part, fmt).date())
            except ValueError:
                return {"error": "invalid"}

    for offset, expr in RELATIVE.items():
        if re.search(token(expr), text):
            dates.add(today + timedelta(days=offset))
            text = re.sub(token(expr), " ", text)
    for i, expr in enumerate(DAYS):
        if re.search(token(expr), text):
            dates.add(today + timedelta(days=(i - today.weekday()) % 7))
    for n in re.findall(r"(?:in |after )(\d{1,3}) days?", text):
        dates.add(today + timedelta(days=int(n)))
    for key, expr in SLOTS.items():
        if re.search(token(expr), text):
            slots.add(key)
    if len(slots) > 1 or len(dates) > 1:
        return {"error": "choose"}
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
