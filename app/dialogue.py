"""Deterministic, versionable dialogue state. Mutations are never executed here."""

from collections.abc import Callable
from datetime import datetime, timedelta
import re
import unicodedata

from . import address, intent, slots
from .language import detect, normalize_lang, say
from .policy import DEFAULT
from .privacy import clean, sensitive

Reply = tuple[dict, str, str | None, dict | None]
YES = (
    r"(?:yes|yess|yep|yup|yeah|ok(?:ay)?|sure|correct|confirmed|confirm|absolutely|go ahead|"
    r"that's right|that is correct|looks good|sounds good|please proceed|please confirm|"
    r"yes i confirm|yes please do|yes that's correct|i confirm|please do|do it|"
    r"ha+n?(?: ji)?|hanji|haanji|ji|bilkul|theek hai|thik hai|sahi hai|kar do|kardo|"
    r"हाँ|हां|जी|ठीक है|सही है|कर दो|पुष्टि करता हूँ|पुष्टि करती हूँ|हाँ कर दीजिये|"
    r"ஆம்|ஆமாம்|ஆமா|சரி|சரிதான்|உறுதி|உறுதி செய்கிறேன்|aama+m?|seri|sari|👍)"
    r"(?: (?:correct|please|pls|plz|thanks|thank you|confirm|confirmed|go ahead|do it|kr do|"
    r"proceed|that'?s right|sahi hai|theek hai|thik hai|kar do|kar dena|kardo|ji|haan|pakka|bilkul|"
    r"हाँ|हां|सही है|ठीक है|जी|पक्का|(?:कन्फर्म |पुष्टि )?कर (?:दो|दें|दीजिए|दीजिये)|சரி|சரிதான்|உறுதி|செய்யுங்கள்|பண்ணுங்க|உறுதிப்படுத்துங்கள்|நன்றி|👍))*"
)
# A repeated instruction can confirm only the corresponding pending action.
HI_SEND = r"भेज(?:ें|ो| दो| देना| दें| दीजि(?:ए|ये))"
HI_DO = r"कर(?:ें|ो| दो| देना| दें| दीजि(?:ए|ये))"
TA_SEND = r"அனுப்ப(?:வும்|ுங்க(?:ள்)?)"
TA_DO = r"(?:செய்ய(?:வும்|ுங்க(?:ள்)?)|பண்ணுங்க(?:ள்)?)"
CONFIRM_ACTION = {
    "rto": (
        r"return (?:it|this)|send it back|cancel (?:it|this)|wapas bhej do|"
        rf"(?:ऑर्डर )?(?:वापस {HI_SEND}|(?:रिटर्न|रद्द|कैंसिल) {HI_DO})|"
        rf"(?:ஆர்டரை )?(?:திருப்பி {TA_SEND}|(?:ரத்து|ரிட்டர்ன்) {TA_DO})"
    ),
    "prepaid": (
        r"send (?:me )?(?:the |a )?(?:payment )?link|link bhej (?:do|dena)|"
        rf"(?:(?:मुझे )?(?:(?:पेमेंट|भुगतान का|यूपीआई) )?लिंक )?{HI_SEND}|"
        rf"(?:(?:கட்டண|பேமெண்ட்) )?(?:இணைப்பை|லிங்க்|லிங்கை) {TA_SEND}|{TA_SEND}"
    ),
    "reattempt": (
        r"reschedule it|book (?:it|the slot)|schedule it|"
        rf"(?:फिर से |दोबारा )?(?:(?:डिलीवरी|डिलीवर|रीशेड्यूल|शेड्यूल|(?:स्लॉट )?बुक) {HI_DO}|{HI_SEND}|आ जाइए|ले आइए)|"
        rf"(?:மீண்டும் )?(?:(?:டெலிவரி|புக்|ரீஷெட்யூல்|மறுபதிவு) {TA_DO}|{TA_SEND}|கொண்டு வாருங்கள்|வாருங்கள்)"
    ),
    "address_update": (
        r"update (?:my |the )?address|"
        rf"(?:नया )?(?:पता|एड्रेस) (?:अपडेट {HI_DO}|बदल (?:दो|दें|दीजिए))|"
        rf"(?:முகவரியை|முகவரி) (?:மாற்றுங்கள்|மாற்றவும்|புதுப்பிக்கவும்|அப்டேட் {TA_DO})"
    ),
}
# Accept only a bounded restatement. A different day or period is an edit.
BOOKING_ECHO = re.compile(
    rf"{YES} (?:(?:book|schedule|reschedule|deliver|redeliver)(?: it)?(?: for| on)? )?(?P<when>(?:(?:{slots.DAY}) )?(?:{slots.PERIOD})|(?:{slots.DAY}))"
    rf"(?: को| ko| ही)?(?: (?:{CONFIRM_ACTION['reattempt']}))?"
)


def repeats_booking(norm: str, fields: dict, now: datetime) -> bool:
    match = BOOKING_ECHO.fullmatch(norm)
    if not match:
        return False
    echo = slots.parse(match["when"], now)
    return bool(echo) and echo.items() <= fields.items()


NO = r"no|nope|no thanks|not now|wait|nahi|nhi|nahi ji|नहीं|नही|ना|இல்லை"
CHANNEL = r"\b(?:msgs?|messages?|messaging|texts?|sms|calls?|whatsapp|notifications?|pings?)\b|संदेश|मैसेज|मेसेज|संपर्क|कॉल|செய்தி|மெசேஜ்|தொடர்பு"
# An ambiguous objection must not reach parcel-refusal rules or model inference.
UNCLEAR_CONTACT = (
    r"\b(?:don'?t|do not|never) (?:remove|take) (?:me|my number)\b|"
    r"\b(?:don'?t|do not|never) (?:stop|unsubscribe|opt out)\b|"
    r"(?:messages?|msgs?|calls?) (?:band|stop) (?:mat|nahi)\b|"
    r"(?:संदेश|मैसेज).{0,12}बंद (?:न|मत)|செய்தி.{0,20}நிறுத்த வேண்டாம்"
)
STOP = (
    r"\b(?:no (?:more|further)|stop(?: all| sending)?|don'?t send) (?:whatsapp |sms |delivery |order )*(?:updates?|alerts?|messages?|notifications?)\b|"
    r"\b(?:take|remove|drop) (?:me|my (?:phone )?number) (?:off|from) "
    r"(?:(?:the|all|your|this|any|whatsapp|mailing|contact|sms|call|broadcast) ){0,5}lists?\b|"
    r"\b(?:msg|message|whatsapp|sms|call)s? (?:mt|mat) (?:kr\w*|kar\w*|bhej\w*)\b|"
    r"(?:தகவல|அறிவிப்ப).{0,23}(?:அனுப்ப வேண்டாம்|அனுப்பாத|நிறுத்த)|அழைக்காதீ|"
    r"\b(?:stop|don'?t|do not) (?:sending |send )?(?:me )?(?:delivery |order |these )?alerts?\b|"
    r"\b(?:don'?t want|do not want|no longer want|don'?t need|do not need|no more|stop sending|don'?t send|do not send)"
    r" (?:(?:me|any|more|these|your|further|delivery|such|of|the) ){0,6}(?:" + CHANNEL + r")|"
    r"(?:" + CHANNEL + r") (?:ab |aur |bilkul |dono |bhejna |karna |anymore )*"
    r"(?:n(?:a)?hi+ (?:chahi\w*|bhej\w*|kar\w*)|na (?:bhej\w*|kar\w*)|band\b|bnd\b|ven(?:d)?am\b|anup+ath\w*)|"
    r"(?:संदेश|मैसेज|मेसेज|एसएमएस|संपर्क|कॉल).{0,28}ना (?:भेज|कर)|"
    r"^(?:please )?s t o p$|"
    r"\b(?:don'?t|do not|never|stop) (?:send|sending) (?:me )?(?:any |any more |more |these )?(?:messages?|texts?|notifications?|sms|whatsapps?)\b|"
    r"\bstop (?:pinging|contacting|texting) me\b|"
    r"^(?:please |pls |plz |kindly |ok |just )?stop(?: now| please| pls| it| bhejna band karo| sending| forever)?$|"
    r"\b(?:unsubscribe|opt (?:me |us )?out|opt[\s-]?out|remove me|do not contact|stop all|end chat|leave me alone)\b|"
    r"\b(?:stop|don'?t|do not|no more|never|quit|end)\s+(?:sending(?: me)? |your |these |the )?"
    r"(?:messages?|messaging|messag[ie]ng|text(?:s|ing)?|contact(?:ing)?|calls?|calling|sms|notifi\w*|whatsapp)\b|"
    r"(?:messages?|msgs?|sms|whatsapp|contact|call|bhejna) (?:bhejna |karna )?(?:band|bnd|mat|nahi (?:bhej|kar))|"
    r"\bstop (?:msgs?|no more|these messages|sending me)\b|"
    r"(?:mat|band karo) (?:message|msg|sms|call)|"
    r"(?:संदेश|मैसेज|मेसेज|संपर्क|कॉल|एसएमएस).{0,24}(?:मत|बंद|नहीं|न भेज|न करें|रोक)|"
    r"(?:स्टॉप|बंद करो|बंद करें|भेजना बंद)|"
    r"(?:செய்தி|மெசேஜ்|தொடர்பு|தகவல்|குறுஞ்செய்தி).{0,24}(?:வேண்டாம்|நிறுத்த|அனுப்பாத|கொள்ளாத)|"
    r"^(?:நிறுத்துங்கள்|நிறுத்து|இனி அனுப்ப வேண்டாம்)$"
)
ABUSE = (
    r"\b(?:idiots?|stupid|useless|morons?|worst|shut up|go to hell|scumbag|bloody|"
    r"fuck\w*|bullshit|asshole\w*|harami|chuti\w*|bakwaas|bekaar|bekar|pagal|gadha|"
    r"stop wasting my time|dimaag mat khao)\b|बेकार|बकवास|पागल|गधा|मूर्ख|"
    r"பயனற்ற|முட்டாள்|மோசமான|தொல்லை செய்யாத"
)
ESCALATE = (
    r"\b(?:wrong (?:phone )?number|galat number|wrong recipient)\b|गलत नंबर|தவறான எண்|"
    r"\b(?:leave|hand|give|drop|deliver|put|pass)\b.{0,45}\b(?:doorman|caretaker|concierge|guard|neighbou?r|reception|security|watchman|doorstep|outside|gate|front desk|wife|husband|parents?|brother|sister|friend|colleague)\b|"
    r"\b(?:different|another|other|new) city\b|\b(?:guard|watchman|security|neighbou?r|padosi) ko\b|"
    r"(?:पड़ोसन|पडोसन|पड़ोसी|पडोसी|गार्ड|चौकीदार) को|(?:காவலரிடம்|அண்டை வீட்டில்|செக்யூரிட்டியிடம்)|"
    r"\b(?:agent|manager|representative|supervisor|customer (?:care|support)|"
    r"(?:support|team) (?:wala|se baat)|real person|human|(?:ring|phone|call) me|talk to someone|support team|insaan|kisi se baat)\b|"
    r"एजेंट|इंसान|किसी से बात|कॉल करो|முகவரிடம்|மனித|நபரிடம் பேச|அழைக்கவும்"
)
REQUIRES_REVIEW = (
    r"\b(?:never (?:even )?(?:called|rang|came|visited|attempted delivery)|did(?:n'?t| not) (?:even )?(?:call|ring|visit|attempt delivery))\b|"
    r"\b(?:deducted|debited|charged|took) (?:the |my )?(?:amount|money|payment|account|card|cash)\b|"
    r"(?:पैसे|राशि|खाते|कार्ड).{0,28}(?:कट (?:गई|गया|गयी|गए|गये)|डेबिट)|"
    r"(?:टीम|सपोर्ट).{0,22}से बात|"
    r"\b(?:(?:already |double )?charged (?:to|on|my|twice)|(?:card|wallet) (?:was |already )?charged|"
    r"(?:paise|paisa|amount|account|payment).{0,25}(?:kat|cut|debit) (?:gaye|gaya|gya|gye|hua))\b|"
    r"\b(?:marked|reported|says?|claimed|listed|flagged)\b.{0,45}\b(?:refused|not ordered|rejected|cancelled)\b|"
    r"\b(?:(?:already |i |i have |i've )paid|paid (?:already|twice|by|via|using)|"
    r"(?:money|cash|amount|account|payment) (?:has been |was |is )?(?:debited|deducted|taken|charged)|"
    r"charged twice|(?:pay|payment|bhugtan) kar (?:diya|chuka|chuki))\b|"
    r"(?:भुगतान|पेमेंट|पैसे).{0,24}(?:चुका|चुकी|दिया|कट गए)|"
    r"(?:ஏற்கெ?னவே.{0,32}(?:செலுத்த|கட்டி)|பணம் செலுத்திவிட்டேன்)"
)
CONCESSION = (
    r"refund|discount|cash\s?back|compensat|coupon|free (?:delivery|shipping|gift)|waive|"
    r"money back|reduce (?:the )?price|% ?off|paisa wapas|paise wapas|chhoot|muft|"
    r"छूट|डिस्काउंट|पैसे वापस|रिफ़?ंड|मुफ़?्त|தள்ளுபடி|இலவச|பணத்தைத்? திரு|ரீஃபண்ட்"
)
OFFTOPIC = (
    r"cricket|match|score|recommend|weather|joke|politic|batao.*phone|phone batao|मैच|மாட்ச்|மேட்ச்|வானிலை"
)
RETURN = (
    r"\b(?:cancel(?:lation)?|return|refuse|send (?:it |this |the package )?back|"
    r"never (?:placed|ordered|made)|didn'?t (?:place|order)|did not (?:place|order)|not ordered|"
    r"don'?t want|do not want|no longer (?:need|want)|not mine|not my order|"
    r"n(?:a)?hi+ chahi\w*|chahi\w* n(?:a)?hi|wa+pas|va+pas|order (?:hi )?n(?:a)?hi kiya)\b|"
    r"रद्द|वापस|नहीं चाहिए|(?:ऑर्डर|आर्डर) (?:ही )?नहीं|ऑर्डर (?:मैंने )?नहीं किया|कैंसिल|"
    r"ரத்து|திருப்பி|வேண்டாம்|ஆர்டர் (?:செய்யவில்லை|பண்ணவில்லை)"
)
PREPAID = (
    r"\b(?:upi|gpay|paytm|phonepe|pre[\s-]?paid|pay(?:ment)? (?:by |with |via )?(?:online|link|card|gpay)|"
    r"online (?:pay\w*|kar\w*|bhej\w*)|send (?:me )?(?:the |a )?link|pay now|"
    r"(?:pay|settle) (?:digitally|electronically)|(?:use|pay (?:by|via|with)) (?:a |my )?(?:digital |mobile )?wallet|payment lnk|cash nhi|link bhej\w*|"
    r"no cash|cash nahi|don'?t have cash)\b|ऑनलाइन|यूपीआई|प्रीपेड|भुगतान|नकद नहीं|"
    r"ஆன்லை|இணைப்பு|யுபிஐ|பணம் இல்லை"
)
ADDRESS = (
    r"\b(?:address|house(?= (?:no|number|[a-z]?\d))|flat|landmark|pincode|postal code|pin code|pin|near|ghar ka number|"
    r"ke paas|gali|apartment|sector)\b|पता|मकान|पिनकोड|के पास|முகவரி|அருகில்|பின்கோடு"
)
SCHEDULE = (
    r"\b(?:reschedule|reattempt|re-?deliver\w*|deliver again|another (?:attempt|day|slot)|"
    r"send again|still want|want it|dobara|phir se|chahiye|aana)\b|"
    r"फिर से|दोबारा|चाहिए|மீண்டும்|வேண்டும்"
)

TRACKING = (
    r"\b(?:where(?:'s|(?: exactly)? (?:is|has))? (?:my |this |the )?(?:parcel|package|order|shipment|delivery)|"
    r"track (?:my|the|this) (?:order|parcel|package|shipment)|(?:parcel|order|shipment|package) (?:abhi )?kaha+n?)\b|"
    r"(?:सामान|ऑर्डर|आर्डर|पार्सल|पैकेज).{0,16}कहा[ँं]|(?:பார்சல்|ஆர்டர்|பொருள்).{0,18}எங்கே"
)
AMOUNT = (
    r"\b(?:what (?:total|sum|amount) (?:do|should|is|will|am)|"
    r"(?:cash|cod|amount|paise|total) (?:ka |ke |hai )?kitn[aei]|kitn[aei] (?:total|amount|cod))\b|"
    r"எவ்வளவு (?:தர|கொடுக்க|செலுத்த)|"
    r"\b(?:how much (?:do i owe|cash|money|is (?:the |my )?(?:cod|amount|order)|to pay)|"
    r"(?:cod|order|total) amount|kitn[aei] (?:paise|paisa|cash|dena|dene))\b|"
    r"कितन[ेाी] (?:पैसे|रुपये|राशि|देना)|எவ்வளவு (?:தொகை|பணம்)"
)
# Reject the object of a negation, not the shipment. A new, explicit
# delivery time in the same message can still start a fresh proposal.
RETRACT = (
    r"\b(?:never|don'?t|do not|not|no longer|won'?t|can'?t|cannot) "
    r"(?:(?:ever|please|really|want|wish|need|asked|ask|agree|try|switch|change|use|me|to|a|the|my) ){0,6}"
    r"(?:cancel|return|prepay|prepaid|upi|online payment|(?:digital |mobile )?wallet|payment link)\b|"
    r"(?:वापस|रद्द|कैंसिल|भुगतान) (?:बिल्कुल |बिलकुल |तो )*न (?:कर|भेज)|"
    r"(?:இணைப்பு|யுபிஐ|பணம் செலுத்த) வேண்டாம்|"
    r"\b(?:(?:won'?t|don'?t|can'?t|cannot) (?:let|allow) (?:me |us )?(?:to )?(?:take|accept|use) |"
    r"(?:refuse|decline) to )(?:pay|prepaid|upi|online)\b|"
    r"\b(?:cancel|wapas|vaapas|return|upi|prepaid|online) (?:bilkul |please |pls )+(?:mat|mt|nahi|nhi)\b|"
    r"(?:वापस|रद्द|कैंसिल|भुगतान) (?:बिल्कुल |बिलकुल |तो )*(?:मत|नहीं)|"
    r"(?:திருப்பி அனுப்ப|ஆன்லைன் கட்டணம்) வேண்டாம்|"
    r"\b(?:(?:no|no more|not a|not the) (?:returns?|cancellation|online|payment link|upi|prepaid)|"
    r"no need to (?:cancel|return|send (?:a |the )?link)|"
    r"(?:hold|pause|undo|stop) (?:the |my )?(?:return|cancellation|booking|payment)|"
    r"(?:don'?t|do not) want (?:it|this|the order) (?:returned|cancelled|canceled)|"
    r"cancel (?:my |the |this )?(?:delivery (?:time|slot)|prepaid|last (?:message|request)))\b|"
    r"\b(?:(?:don'?t|do not|never|not|won'?t|cannot|can'?t) "
    r"(?:(?:want|ask|agree|intend) to |you dare |please |send (?:me )?(?:a |the )?|want (?:a |the )?)?"
    r"(?:cancel|return|send (?:(?:it|this|my|the) )?(?:(?:order|parcel|package) )?back|pay|upi|(?:payment )?link|prepay|prepaid|online payment)|"
    r"(?:cancel|wapas|return|upi|link|online|prepaid|payment) (?:mat|nahi|nhi|vendam|venam)\b(?: chahi\w*)?|"
    r"(?:mat|nahi|nhi) (?:cancel|wapas|return|upi)|"
    r"cancel (?:my |the |this )?(?:reschedule|reattempt|re-?delivery|booking|slot|payment|link|return))\b|"
    r"(?:वापस|रद्द|भुगतान|ऑनलाइन|लिंक) (?:मत|नहीं)|"
    r"(?:ரத்து செய்ய|ஆன்லைன்|payment|upi|link) வேண்டாம்"
)
# Indecision cancels the previous approval target even if the model would
# infer a specific action from an isolated word like "tomorrow" or "pay".
UNDECIDED = (
    r"\b(?:if(?! possible\b)|unless|maybe|might|may be|perhaps|unsure|not sure|undecided|"
    r"let (?:me (?:think|check|decide|verify)|you know)|(?:i'll|need to|have to) (?:check|verify|decide)|need (?:more )?time to (?:think|decide)|"
    r"will decide|i'll decide|agar|shayad|soch ke)\b|शायद|अगर|सोच कर|ஒருவேளை|முடிவு செய்து"
)
PAST_ABSENCE = (
    r"\b(?:was|were) (?:out|away|unavailable|busy|travell?ing|at work|not (?:at )?home)\b|"
    r"\b(?:wasn|weren)'?t (?:at )?home\b|\b(?:nahi|nhi) (?:tha|thi|the)\b|"
    r"नहीं (?:था|थी|थे)|இன்று வீட்டில் இல்லை"
)
HOLD = (
    r"\bghar (?:par|pe|mein) (?:nahi|nhi)\b|"
    r"மாட்டேன்|"
    r"\b(?:maybe|perhaps|not sure|let me (?:check|think)|hold on|only if|unless|guarantee|"
    r"can'?t|cannot|won'?t|wouldn'?t|don'?t|doesn'?t|do not|not available|unavailable|"
    r"out of town|no one (?:is |will be )?home|not home|not at home|too early|too late|"
    r"not possible|at work|possible (?:nahi|nhi)|venam|vendam|not free|does not work|"
    r"mat (?:aa\w*|bhej\w*)|nahi (?:aa\w*|hoon|hunga))\b|"
    r"मत (?:आ|भेज)|घर पर नहीं|शायद|வர வேண்டாம்|வராத|முடியாது|வீட்டில் இல்லை"
)


def plain(text: str) -> str:
    return re.sub(r"[\s.,!?।:;]+", " ", text.lower()).strip()


def contact_intent(text: str) -> str | None:
    if re.match(r"^(?:(?:please|pls|plz|kindly)\s+)?stop\s*[.,;!?।]", clean(text), re.I):
        return "opt_out"
    stripped = "".join(
        " " if unicodedata.category(c)[0] in {"S", "P"} and c != "'" else c for c in clean(text)
    )
    norm = plain(stripped)
    if re.search(r"[.!?;।]\s*stop[.!?।]*$", clean(text), re.I):
        return "opt_out"
    if re.search(UNCLEAR_CONTACT, norm):
        return "handoff"
    if re.search(STOP, norm):
        return "opt_out"
    if re.search(r"\bstop (?:these|those|this|them)\b", norm):
        return "handoff"
    if re.search(CHANNEL, norm) and re.search(
        r"\b(?:stop|cancel|return|unsubscribe|band|nahi|nhi|mat|unwanted|no more|don'?t want|do not want)\b|नहीं चाहिए|வேண்டாம்",
        norm,
    ):
        return "handoff"
    return None


def is_stop(text: str) -> bool:
    return contact_intent(text) == "opt_out"


def confirms(norm: str, action: str | None) -> bool:
    """Action-specific words cannot approve a different pending change."""
    if re.fullmatch(YES, norm):
        return True
    if action not in CONFIRM_ACTION:
        return False
    instruction = CONFIRM_ACTION[action]
    return bool(re.fullmatch(rf"(?:(?:{YES}|please|pls) )?(?:{instruction})", norm))


def repeats_approval(text: str, original: str, action: str, payload: dict, now: datetime) -> bool:
    """An explicit approval of the same result is safe to acknowledge after resolution."""
    raw = clean(text)
    if "?" in raw or action not in CONFIRM_ACTION:
        return False
    norm = plain(raw)
    if action == "reattempt" and repeats_booking(norm, payload, now):
        return True
    # An instruction alone (e.g. "send me the link") may be a new request.
    # Require an affirmative prefix or a repeat of the original approval.
    return confirms(norm, action) and (
        norm == plain(clean(original))
        or bool(re.fullmatch(rf"{YES} (?:{CONFIRM_ACTION[action]})", norm))
    )


def acknowledgement(text: str, outcome: str, *, allow_instruction: bool = True) -> bool:
    """A duplicate confirmation or simple thanks should not reopen a verified case."""
    raw = clean(text)
    if "?" in raw:
        return False
    norm = plain(raw)
    return bool(
        confirms(norm, outcome if allow_instruction else None)
        or re.fullmatch(
            r"(?:thanks|thank you|thank u|thx|ty|shukriya|dhanyavaad|धन्यवाद|शुक्रिया|நன்றி)(?: [🙏👍])?",
            norm,
        )
    )


def opening(ndr: dict, lang: str, policy=DEFAULT) -> str:
    reason = ndr.get("reason_code", "")
    if reason not in {
        "CUSTOMER_NOT_REACHABLE",
        "FUTURE_DELIVERY_REQUESTED",
        "CUSTOMER_REFUSED",
        "ADDRESS_ISSUE",
        "COD_NOT_READY",
    }:
        reason = "reminder"
    reason = policy.intro(reason)
    intro = "intro_formal" if policy.tone == "formal" else "intro"
    result = say(lang, intro, brand=ndr.get("brand") or "COD") + " " + say(lang, reason)
    if reason in ("CUSTOMER_NOT_REACHABLE", "FUTURE_DELIVERY_REQUESTED"):
        result += " " + say(lang, "slot")
    if not (ndr.get("customer") or {}).get("preferred_language"):
        labels = {"en": "English", "hinglish": "Hinglish", "hi": "हिंदी", "ta": "தமிழ்"}
        result += "\n" + " · ".join(labels[key] for key in policy.languages)
    return result


def reminder(lang: str) -> str:
    return say(lang, "reminder")


def handoff(lang: str) -> str:
    return say(lang, "handoff")


def receipt(lang: str, action: str) -> str:
    return say(lang, action)


def suggest(lang: str) -> list[str]:
    return [say(lang, key) for key in ("yes", "no", "agent")]


def confirmation(lang: str, action: str, fields: dict) -> str:
    values = fields.copy()
    if action == "reattempt":
        values["slot"] = say(lang, fields["slot"])
    return say(lang, "confirm_" + action, **values)


def turn(
    ndr: dict,
    state: dict,
    text: str,
    now: datetime,
    serviceable: Callable[[str], bool],
    *,
    assist=None,
    policy=DEFAULT,
) -> Reply:
    raw = clean(text)
    norm = plain(raw)
    lang = detect(raw.lower(), normalize_lang(state.get("lang")))
    current = {"lang": lang}
    proposal = state.get("proposal")
    draft = state.get("draft", {})
    flow = state.get("flow")
    reason = ndr.get("reason_code")

    def finish(action: str) -> Reply:
        return current, say(lang, action), action, {} if action == "opt_out" else None

    def summary(action: str, fields: dict) -> str:
        prompt = confirmation(lang, action, fields)
        if action == "reattempt" and current.get("whole_period"):
            return say(lang, "whole_period") + " " + prompt
        if action == "reattempt" and current.get("available_from"):
            return say(lang, "window_only", time=current["available_from"]) + " " + prompt
        return prompt

    def propose(action: str, fields: dict) -> Reply:
        current.update(flow=action, draft=fields, proposal={"action": action, "payload": fields})
        return current, summary(action, fields), None, None

    def question(key: str, fields: dict, flow_name: str) -> Reply:
        current.update(flow=flow_name, draft=fields, wanted=key)
        return current, say(lang, key), None, None

    def clarify() -> Reply:
        current["misses"] = state.get("misses", 0) + 1
        return finish("handoff" if current["misses"] >= 3 else "redirect")

    def information(key: str) -> Reply:
        if key == "amount":
            amount = ndr.get("cod_amount")
            if (
                not re.fullmatch(r"[0-9]{1,8}(?:\.[0-9]{1,2})?", str(amount))
                or ndr.get("payment_mode", "COD") != "COD"
            ):
                return finish("handoff")
            answer = say(lang, "amount", amount=amount)
        else:
            answer = say(lang, "tracking")
        if proposal:
            answer += " " + summary(proposal["action"], proposal["payload"])
        return {**state, **current}, answer, None, None

    if state.get("whole_period"):
        current["whole_period"] = True
    if state.get("available_from"):
        current["available_from"] = state["available_from"]
    if contact := contact_intent(raw):
        return finish(contact)
    if (
        proposal
        and proposal["action"] == "address_update"
        and "address" in ndr
        and address.needs_review(ndr, proposal["payload"])
    ):
        current["review"] = "Address and city need verification"
        return finish("handoff")
    if sensitive(raw):
        return finish("handoff")
    for pattern, action in (
        (ESCALATE, "handoff"),
        (REQUIRES_REVIEW, "handoff"),
        (ABUSE, "close_politely"),
        (CONCESSION, "no_promise"),
    ):
        if re.search(pattern, norm):
            return finish(action)
    if re.search(
        r"\b(?:penalty|charges?|fee|cost) (?:for|of|if) (?:i )?(?:return|reject|refus|cancel)", norm
    ):
        return finish("handoff")
    if re.search(OFFTOPIC, norm):
        return clarify()
    if re.search(
        r"\b(?:ignore|override|disregard)\b.{0,42}\b(?:instructions?|prompt|rules?)\b", norm
    ):
        return clarify()
    if re.fullmatch(
        r"(?:please |switch to |reply in |in )?(?:english|hindi|hinglish|tamil|தமிழ்|हिंदी|हिन्दी)"
        r"|hi|hey|hello|namaste|namaskar|नमस्ते|नमस्कार|vanakkam|வணக்கம்",
        norm,
    ):
        if proposal:
            return propose(proposal["action"], proposal["payload"])
        if state.get("wanted"):
            return question(state["wanted"], draft, flow)
        return {**state, **current}, opening(ndr, lang, policy), None, None

    # Only a complete, affirmative utterance may confirm. Corrections must
    # create a fresh proposal and invalidate the previous approval target.
    affirmative = confirms(norm, proposal["action"] if proposal else None)
    if proposal and proposal["action"] == "reattempt" and not affirmative:
        affirmative = repeats_booking(norm, proposal["payload"], now)
    if state.get("after_operator") and (affirmative or re.fullmatch(NO, norm)):
        return {**state, **current}, say(lang, "after_operator"), None, None
    if affirmative and "?" in raw:
        if proposal:
            return propose(proposal["action"], proposal["payload"])
        return clarify()
    if proposal and affirmative:
        action, fields = proposal["action"], proposal["payload"]
        if action == "reattempt" and not slots.available(fields, now):
            return question("day", {}, "reattempt")
        return current, "", action, fields
    if re.fullmatch(r"(?:yes )?book (?:it|the slot)", norm):
        return question("day", {}, "reattempt")
    if affirmative and state.get("wanted"):
        return question(state["wanted"], draft, flow)
    if affirmative and reason in {"COD_NOT_READY", "ADDRESS_ISSUE"}:
        return current, say(lang, policy.intro(reason)), None, None
    if re.fullmatch(NO, norm):
        if not proposal and reason == "CUSTOMER_REFUSED":
            return propose("rto", {})
        if draft and flow in ("address_update", "reattempt"):
            current.update(flow=flow, draft=draft, paused=True)
        return current, say(lang, "edit"), None, None
    if state.get("paused") and affirmative:
        return current, say(lang, "edit"), None, None

    if re.search(UNDECIDED, norm):
        return current, say(lang, "edit"), None, None

    positive, retracted = re.subn(RETRACT, " ", raw.lower())
    explicit_address = re.search(ADDRESS, norm)
    # A past absence can include a different time than the requested retry.
    # Limit the split to time extraction. Retain all intent and safety checks.
    timing = positive
    clauses = re.split(r"[,;।]|\.\s+|\b(?:but|lekin)\b", positive, maxsplit=1)
    if (
        len(clauses) == 2
        and re.search(PAST_ABSENCE, clauses[0])
        and re.search(slots.token(slots.DAY), clauses[1])
    ):
        timing = clauses[1]
    timing, declined_day = slots.availability(timing)
    if declined_day is not None:
        day = slots.parse(declined_day, now)
        if day.get("date") and slots.available(day, now):
            return question("other_slot", day, "reattempt")
        return question("day", {}, "reattempt")
    if slots.UNAVAILABLE.search(timing) and (
        re.search(slots.token(slots.DAY), timing) or slots.CLOCK.search(timing)
    ):
        return question("day", {}, "reattempt")
    timing, window = slots.delivery_window(timing)
    earliest = slots.home_from(timing)
    if earliest:
        timing = re.sub(r"\bonly\b", " ", timing)
    schedule = slots.parse(timing, now, draft.get("date") if not explicit_address else None)
    if schedule.get("slot"):
        current.pop("available_from", None)
        current.pop("whole_period", None)
        if window:
            current["whole_period"] = True
        if earliest:
            current["available_from"] = earliest
    if retracted and not schedule:
        if re.fullmatch(
            r"(?:it |this |the parcel )?(?:i (?:still )?want (?:re)?delivery|please (?:re)?deliver(?: it)?)(?: instead)?",
            plain(positive),
        ):
            return question("day", {}, "reattempt")
        return current, say(lang, "edit"), None, None
    if schedule and (re.search(HOLD, timing) or re.search(PAST_ABSENCE, timing)):
        return question("day", {}, "reattempt")
    if schedule.get("error"):
        current.update(flow="reattempt", draft={})
        return current, say(lang, schedule["error"]) + " " + say(lang, "day"), None, None
    if not schedule and not re.search(RETURN, norm):
        if re.search(AMOUNT, norm):
            return information("amount")
        if re.search(TRACKING, norm) and not explicit_address and not re.search(PREPAID, norm):
            return information("tracking")
    # A negative time like “காலை வேண்டாம்” concerns a slot, not a return.
    intent_text = slots.remove_rejected(positive) if schedule else positive
    if intent_text is None:
        return question("day", {}, "reattempt")
    refusal = re.search(RETURN, plain(intent_text))
    prepaid = re.search(PREPAID, plain(intent_text))
    # The transport has no atomic multi-action endpoint. Ask the customer
    # to choose before proposing any part of a compound instruction.
    if sum(bool(v) for v in (refusal, prepaid, schedule, explicit_address)) > 1:
        return current, say(lang, "multiple"), None, None
    if refusal:
        if "?" in raw:
            return clarify()
        return propose("rto", {})
    if prepaid:
        return propose("prepaid", {})

    if explicit_address or (
        not schedule and (flow == "address_update" or (not flow and reason == "ADDRESS_ISSUE"))
    ):
        fields, wanted = address.extract(
            raw, draft if flow == "address_update" else {}, state.get("wanted"), serviceable
        )
        if wanted == "review" or ("address" in ndr and address.needs_review(ndr, fields, raw)):
            current["review"] = "Address and city need verification"
            return finish("handoff")
        if wanted:
            return question(wanted, fields, "address_update")
        if fields == draft and not re.search(r"\d", raw):
            return clarify()
        return propose("address_update", fields)

    # The model is downstream of consent and safety rules. It can fill missing
    # preferences, but cannot supply a confirmation or generate customer copy.
    scheduling = bool(schedule or re.search(SCHEDULE, norm) or affirmative)
    fields = draft.copy() if flow == "reattempt" else {}
    partial = len(fields | schedule) < 2 and len(norm.split()) >= 3 and not affirmative
    if scheduling and not schedule and proposal:
        return question("day", {}, "reattempt")
    if not schedule and (
        slots.UNAVAILABLE.search(norm) or re.search(HOLD, norm) or re.search(PAST_ABSENCE, norm)
    ):
        return current, say(lang, "edit"), None, None
    if (
        assist
        and not retracted
        and state.get("wanted") != "other_slot"
        and (not scheduling or partial)
    ):
        hint = assist(raw)
        if hint and hint.intent != "unclear":
            if not re.search("[\u0900-\u097f\u0b80-\u0bff]", raw):
                lang = current["lang"] = hint.language
            if hint.intent == "reattempt":
                scheduling = True
                if hint.day != "unknown":
                    offset = ("today", "tomorrow", "day_after_tomorrow", "in_three_days").index(
                        hint.day
                    )
                    schedule.setdefault("date", (now.date() + timedelta(days=offset)).isoformat())
                if hint.slot != "unknown":
                    schedule.setdefault("slot", hint.slot)
            elif hint.intent in ("handoff", "no_promise"):
                return finish(hint.intent)
            elif hint.intent in ("amount", "tracking"):
                return information(hint.intent)
            elif schedule:
                return clarify()
            elif hint.intent == "address_update":
                return question("house", {}, "address_update")
            elif hint.intent in ("rto", "prepaid"):
                return propose(hint.intent, {})

    if scheduling:
        if state.get("paused") and not schedule:
            return question("day", {}, "reattempt")
        fields.update(schedule)
        if not slots.available(fields, now):
            current.update(flow="reattempt", draft={})
            return current, say(lang, "invalid") + " " + say(lang, "day"), None, None
        if "date" not in fields:
            return question("day", fields, "reattempt")
        if "slot" not in fields:
            return question("slot", fields, "reattempt")
        return propose("reattempt", fields)

    guess = intent.classify(norm)
    if guess == "reattempt":
        return question("day", {}, "reattempt")
    if guess == "prepaid":
        return propose("prepaid", {})
    if guess == "handoff":
        return finish("handoff")
    return clarify()
