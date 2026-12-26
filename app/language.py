"""Reviewed response patterns. Only insert validated fields into customer copy."""

import re

from .slots import TAMIL_WEEKDAYS

LANGUAGES = ("en", "hinglish", "hi", "ta")
ALIASES = {
    "english": "en",
    "hindi": "hi",
    "हिंदी": "hi",
    "हिन्दी": "hi",
    "tamil": "ta",
    "தமிழ்": "ta",
    "tanglish": "ta",
    **dict(zip(LANGUAGES, LANGUAGES)),
}


def normalize_lang(lang: str | None) -> str:
    return ALIASES.get((lang or "").lower().split("-")[0], "en")


def detect(text: str, previous: str) -> str:
    preference = re.fullmatch(
        r"(?:(?:speak|reply|use|in|switch to|please|talk|respond|change language to) )*"
        r"(english|hindi|hinglish|tamil|தமிழ்|हिंदी|हिन्दी)(?: please| mein| me)?[.!?]*",
        text,
    )
    if preference:
        return normalize_lang(preference[1])
    if re.search("[\u0b80-\u0bff]", text):
        return "ta"
    if re.search("[\u0900-\u097f]", text):
        return "hi"
    if re.search(
        rf"\b({'|'.join(TAMIL_WEEKDAYS)}|ma+lai|ma[dt]hiya+m|vaanga|aama+m?|vanakkam|naalai|na?ala?iku|saayanga+lam|inniku|kaalai|saayankalam|veetla|venum|vendam|varunga)\b",
        text,
    ):
        return "ta"
    if re.search(
        r"\b(kal|kl|aaj|pa?rso+n?|narso+n?|haan?|hanji|h[an]+ji|ji|nahi+|nhi|hai|hoon|hun|"
        r"bhai|bhaiya|kardo|karo|karna|chahiye|chahie|bhej\w*|aana|aao|aaoge|"
        r"subah|shaam|sham|dopahar|dopher|ghar|kaise|kyun|kaun|kya|theek|sahi|batao|"
        r"lunga|mujhe|mera|wapas|vaapas|galat|bekaar|pagal|abhi|mat|maine|namaste|"
        r"namaskar|bataiye|meri|kab|kahan|kitne|paise|paisa|kijiye|dijiye|dena)\b",
        text,
    ):
        return "hinglish"
    if re.search(
        r"\b(i|my|deliver|please|thanks|tomorrow|today|need|want|can|send|pay|"
        r"cancel|return|help|would|give|who|what|why|order|have|morning|evening|"
        r"afternoon|you|your|could|how|day|wrong|change|the|to|was|are|hello|hey|hi)\b",
        text,
    ):
        return "en"
    return normalize_lang(previous)


COPY = {
    "review": (
        "The earlier change was already recorded. I’ve passed your message to the delivery team for review. No further change has been made.",
        "Pehla change record ho chuka hai. Aapka message delivery team ko bhej diya hai. Abhi koi naya change nahi hua.",
        "पहला बदलाव दर्ज हो चुका है। मैंने आपका संदेश डिलीवरी टीम को भेज दिया है। अभी कोई नया बदलाव नहीं हुआ है।",
        "முந்தைய மாற்றம் பதிவாகிவிட்டது. உங்கள் செய்தியை விநியோகக் குழுவிற்கு அனுப்பியுள்ளேன். இதுவரை வேறு மாற்றம் செய்யப்படவில்லை.",
    ),
    "amount": (
        "The cash amount due on delivery is ₹{amount}.",
        "Delivery par ₹{amount} cash dena hai.",
        "डिलीवरी पर ₹{amount} नकद देने हैं।",
        "டெலிவரியின் போது ₹{amount} பணமாகச் செலுத்த வேண்டும்.",
    ),
    "tracking": (
        "The last delivery attempt was unsuccessful. I can help arrange another attempt or connect you with the team for an update.",
        "Pichhli delivery nahi ho paayi. Dobara delivery chahiye ya team se update lena hai?",
        "पिछली डिलीवरी नहीं हो पाई। दोबारा डिलीवरी चाहिए या टीम से जानकारी लेना चाहेंगे?",
        "கடைசி முயற்சியில் டெலிவரி செய்ய முடியவில்லை. மீண்டும் முயற்சிக்க வேண்டுமா அல்லது குழுவிடம் விவரம் கேட்கலாமா?",
    ),
    "intro_formal": (
        "Dear customer, Dellivery is contacting you regarding your {brand} order.",
        "Namaskar, Dellivery ki taraf se aapke {brand} order ke sambandh mein sampark kar rahe hain.",
        "प्रिय ग्राहक, डेलिवरी की ओर से आपके {brand} ऑर्डर के संबंध में संपर्क कर रहे हैं।",
        "அன்புள்ள வாடிக்கையாளரே, உங்கள் {brand} ஆர்டர் தொடர்பாக டெல்லிவரி சார்பாகத் தொடர்பு கொள்கிறோம்.",
    ),
    "limited": (
        "The last delivery attempt failed. How can we help?",
        "Pichhli delivery nahi ho paayi. Hum kaise madad karein?",
        "पिछली बार डिलीवरी नहीं हो पाई। हम कैसे मदद करें?",
        "கடந்த முறை வழங்க முடியவில்லை. நாங்கள் எப்படி உதவலாம்?",
    ),
    "intro": (
        "Hi! This is Dellivery about your {brand} order.",
        "Namaste! Dellivery se aapke {brand} order ke baare mein message hai.",
        "नमस्ते! हम Dellivery से आपके {brand} ऑर्डर के बारे में बात कर रहे हैं।",
        "வணக்கம்! உங்கள் {brand} ஆர்டர் குறித்து Dellivery சார்பாகத் தொடர்பு கொள்கிறோம்.",
    ),
    "CUSTOMER_NOT_REACHABLE": (
        "We couldn’t reach you. Which day and time would suit you for another attempt?",
        "Aapse contact nahi ho paaya. Dobara delivery kis din aur kis time karein?",
        "आपसे संपर्क नहीं हो पाया। दोबारा डिलीवरी किस दिन और किस समय करें?",
        "உங்களைத் தொடர்பு கொள்ள முடியவில்லை. மீண்டும் எந்த நாள், எந்த நேரத்தில் வரலாம்?",
    ),
    "FUTURE_DELIVERY_REQUESTED": (
        "You asked us to come later. Which day and time would you prefer?",
        "Aapne baad mein aane ko kaha tha. Kaunsa din aur time theek rahega?",
        "आपने बाद में आने को कहा था। कौन सा दिन और समय ठीक रहेगा?",
        "பிறகு வரச் சொன்னீர்கள். எந்த நாள், எந்த நேரம் வசதியாக இருக்கும்?",
    ),
    "ADDRESS_ISSUE": (
        "We couldn’t locate your address. Please share the house number, street, landmark and six-digit PIN.",
        "Address nahi mila. House number, gali, landmark aur 6-digit PIN bata dijiye.",
        "आपका पता नहीं मिल पाया। मकान नंबर, गली, पास की पहचान और छह अंकों का पिनकोड बताइए।",
        "முகவரியைக் கண்டுபிடிக்க முடியவில்லை. வீட்டு எண், தெரு, அருகிலுள்ள அடையாளம், ஆறு இலக்க அஞ்சல் குறியீடு தர முடியுமா?",
    ),
    "COD_NOT_READY": (
        "Cash wasn’t available. Would you like an online payment link or another delivery time?",
        "Cash ready nahi tha. Online payment link chahiye ya kisi aur time delivery karein?",
        "नकद उपलब्ध नहीं था। ऑनलाइन भुगतान का लिंक चाहिए या डिलीवरी का समय बदलें?",
        "கையில் பணம் இல்லாததால், ஆன்லைனில் பணம் செலுத்த இணைப்பு வேண்டுமா அல்லது வேறு நேரத்தில் வரலாமா?",
    ),
    "CUSTOMER_REFUSED": (
        "The parcel wasn’t accepted. Do you still want it, or should we arrange a return?",
        "Parcel accept nahi hua. Aapko abhi bhi chahiye ya wapas bhej dein?",
        "पार्सल स्वीकार नहीं हुआ। क्या आपको अभी भी चाहिए या वापस भेज दें?",
        "பார்சல் ஏற்கப்படவில்லை. உங்களுக்கு இன்னும் வேண்டுமா அல்லது திருப்பி அனுப்பலாமா?",
    ),
    "slot": (
        "Morning, afternoon or evening?",
        "Subah, dopahar ya shaam?",
        "सुबह, दोपहर या शाम?",
        "காலை, மதியம் அல்லது மாலை?",
    ),
    "day": (
        "Which day? Choose today or one of the next three days, excluding Sunday.",
        "Kaunsa din? Aaj se agle 3 din tak, Sunday chhod kar.",
        "कौन सा दिन ठीक रहेगा? आज से अगले तीन दिनों तक, रविवार छोड़कर।",
        "எந்த நாள்? இன்று முதல் அடுத்த மூன்று நாட்களுக்குள் ஞாயிறு தவிர ஒரு நாளைத் தேர்ந்தெடுக்கவும்.",
    ),
    "invalid": (
        "That time isn’t available. ",
        "Woh time available nahi hai. ",
        "वह समय उपलब्ध नहीं है। ",
        "அந்த நேரம் கிடைக்கவில்லை. ",
    ),
    "choose": (
        "Please choose just one date and time.",
        "Ek hi din aur time bataiye.",
        "एक ही दिन और समय चुनिए।",
        "ஒரு நாளையும் நேரத்தையும் மட்டும் தேர்வு செய்யவும்.",
    ),
    "morning": ("morning", "subah", "सुबह", "காலை"),
    "afternoon": ("afternoon", "dopahar", "दोपहर", "மதியம்"),
    "evening": ("evening", "shaam", "शाम", "மாலை"),
    "other_slot": (
        "Which other delivery window would work that day?",
        "Us din kaunsa doosra time theek rahega?",
        "उस दिन किस दूसरे समय पर आना ठीक रहेगा?",
        "அன்று வேறு எந்த நேரம் வசதியாக இருக்கும்?",
    ),
    "whole_period": (
        "We can’t guarantee that exact time range. We can only request the full delivery slot.",
        "Exact time ki guarantee nahi hai. Sirf poora delivery slot book ho sakta hai.",
        "उस समय की गारंटी नहीं है। केवल पूरे स्लॉट के लिए अनुरोध कर सकते हैं।",
        "குறிப்பிட்ட நேரத்திற்கு உத்தரவாதம் இல்லை. முழு நேரப் பகுதியை மட்டுமே தேர்வு செய்யலாம்.",
    ),
    "after_operator": (
        "Before I make a change, please tell me what you agreed with the team. Do you want a return, another delivery, or something else?",
        "Team se kya tay hua? Parcel wapas bhejna hai, dobara delivery chahiye ya kuch aur?",
        "टीम से क्या बात तय हुई? पार्सल वापस भेजें, दोबारा डिलीवरी करें या कुछ और?",
        "குழுவுடன் என்ன முடிவு செய்தீர்கள்? திருப்பி அனுப்ப வேண்டுமா, மீண்டும் வர வேண்டுமா அல்லது வேறு உதவி வேண்டுமா?",
    ),
    "window_only": (
        "I can’t guarantee arrival from {time} onward. The courier can only book the full window.",
        "{time} ke baad aane ki guarantee nahi hai. Sirf poora slot book ho sakta hai.",
        "{time} के बाद पहुँचने की गारंटी नहीं है। केवल पूरा स्लॉट बुक हो सकता है।",
        "{time} மணிக்குப் பிறகு வருவதை உறுதிசெய்ய முடியாது. முழு நேரப் பகுதியை மட்டுமே பதிவு செய்ய முடியும்.",
    ),
    "confirm_reattempt": (
        "Shall I book another delivery for {date}, {slot}? Please confirm.",
        "{date}, {slot} ki delivery book kar doon? Confirm kijiye.",
        "{date}, {slot} को दोबारा डिलीवरी तय कर दूँ? कृपया पुष्टि करें।",
        "{date}, {slot} மீண்டும் வரலாமா? உறுதி செய்யவும்.",
    ),
    "house": (
        "Please share the house or flat number and street.",
        "House ya flat number aur gali bataiye.",
        "मकान या फ़्लैट नंबर और गली बताइए।",
        "வீட்டு எண் மற்றும் தெருவைக் குறிப்பிடவும்.",
    ),
    "landmark": (
        "What’s a nearby landmark?",
        "Paas ka landmark bataiye.",
        "पास में कौन सा पहचान का स्थान है?",
        "அருகில் உள்ள அடையாளம் என்ன?",
    ),
    "pin": (
        "Please enter a valid six-digit PIN code.",
        "Sahi 6-digit PIN code bataiye.",
        "छह अंकों का सही पिनकोड बताइए।",
        "சரியான ஆறு இலக்க அஞ்சல் குறியீட்டைத் தரவும்.",
    ),
    "outside": (
        "We don’t deliver to this PIN code. Is there another serviceable address?",
        "Is PIN par delivery nahi hoti. Koi doosra address hai?",
        "इस पिनकोड पर डिलीवरी उपलब्ध नहीं है। कोई दूसरा पता है?",
        "இந்த அஞ்சல் குறியீட்டுக்குச் சேவை இல்லை. வேறு முகவரி உள்ளதா?",
    ),
    "confirm_address_update": (
        "Update the address to {line1}, near {landmark}, PIN {pincode}? Please confirm.",
        "{line1}, {landmark} ke paas, PIN {pincode}. Ye address update kar doon?",
        "{line1}, {landmark} के पास, पिन {pincode}। क्या यह पता अपडेट कर दूँ?",
        "{line1}, {landmark} அருகில், அஞ்சல் குறியீடு {pincode}. முகவரியை மாற்றலாமா?",
    ),
    "confirm_prepaid": (
        "Switch from cash on delivery to prepaid and request a payment link?",
        "Cash ki jagah prepaid kar ke payment link bhej dein?",
        "नकद की जगह प्रीपेड करके भुगतान का लिंक भेजें?",
        "பணமாகக் கொடுப்பதற்குப் பதிலாக முன்பணம் செலுத்தும் இணைப்பை அனுப்பலாமா?",
    ),
    "confirm_rto": (
        "Just to confirm, should we return this parcel to the sender?",
        "Confirm kar dijiye, parcel wapas bhej dein?",
        "कृपया पुष्टि करें, क्या पार्सल वापस भेज दें?",
        "பார்சலை அனுப்பியவருக்கே திருப்பி அனுப்பலாமா? உறுதி செய்யவும்.",
    ),
    "reattempt": (
        "Your delivery has been rescheduled. Thank you!",
        "Delivery reschedule ho gayi. Shukriya!",
        "डिलीवरी का समय बदल दिया गया है। धन्यवाद!",
        "மீண்டும் வருவதற்கான நேரம் பதிவு செய்யப்பட்டது. நன்றி!",
    ),
    "address_update": (
        "Your delivery address has been updated.",
        "Aapka address update ho gaya.",
        "डिलीवरी का पता बदल दिया गया है।",
        "உங்கள் முகவரி மாற்றப்பட்டது.",
    ),
    "prepaid": (
        "Payment link requested. Payment is still pending. Please use only the official link from Dellivery.",
        "Payment link ki request ho gayi. Payment abhi baaki hai. Sirf Dellivery ka official link use kijiye.",
        "भुगतान लिंक का अनुरोध भेज दिया है। भुगतान अभी बाकी है। केवल Dellivery के आधिकारिक लिंक से भुगतान करें।",
        "கட்டண இணைப்பு கோரப்பட்டது. கட்டணம் இன்னும் செலுத்தப்படவில்லை. Dellivery அனுப்பும் அதிகாரப்பூர்வ இணைப்பை மட்டும் பயன்படுத்தவும்.",
    ),
    "rto": (
        "The return has been recorded. Thank you for letting us know.",
        "Return darj ho gaya. Batane ke liye shukriya.",
        "वापसी दर्ज हो गई है। बताने के लिए धन्यवाद।",
        "திருப்பி அனுப்பும் கோரிக்கை பதிவு செய்யப்பட்டது. நன்றி.",
    ),
    "already_recorded": (
        "We’ve already recorded that request. No further change was made.",
        "Aapki request pehle hi darj ho chuki hai. Koi aur badlav nahi hua.",
        "आपका अनुरोध पहले ही दर्ज हो चुका है। कोई नया बदलाव नहीं हुआ है।",
        "உங்கள் கோரிக்கை ஏற்கனவே பதிவு செய்யப்பட்டுள்ளது. வேறு மாற்றம் எதுவும் செய்யப்படவில்லை.",
    ),
    "opt_out": (
        "You’ve opted out. We won’t send more messages.",
        "Ab aapko aur messages nahi bhejenge.",
        "अब हम आपको और संदेश नहीं भेजेंगे।",
        "இனி உங்களுக்கு செய்திகள் அனுப்ப மாட்டோம்.",
    ),
    "close_politely": (
        "Sorry for the trouble. I’ll close this chat. You can contact the support team if needed.",
        "Takleef ke liye maafi. Chat band kar raha hoon. Zarurat ho toh support team se baat kar sakte hain.",
        "परेशानी के लिए क्षमा करें। बातचीत यहीं समाप्त करते हैं। ज़रूरत हो तो सहायता टीम से संपर्क करें।",
        "சிரமத்திற்கு வருந்துகிறோம். உரையாடலை முடிக்கிறோம். உதவி தேவைப்பட்டால் ஆதரவுக் குழுவைத் தொடர்பு கொள்ளலாம்.",
    ),
    "handoff": (
        "I’ve passed this to our delivery team.",
        "Delivery team ko bata diya hai.",
        "आपकी बात डिलीवरी टीम को भेज दी है।",
        "உங்கள் கோரிக்கை விநியோகக் குழுவிற்கு அனுப்பப்பட்டது.",
    ),
    "reminder": (
        "Do you still need help with your delivery?",
        "Delivery mein abhi bhi madad chahiye?",
        "क्या आपको अभी भी डिलीवरी में सहायता चाहिए?",
        "பார்சலைப் பெற இன்னும் உதவி வேண்டுமா?",
    ),
    "no_promise": (
        "I can’t offer refunds, discounts or free delivery. Would you prefer another attempt or a return?",
        "Refund, discount ya free delivery offer nahi kar sakta. Dobara delivery karein ya return?",
        "रिफ़ंड, छूट या मुफ़्त डिलीवरी नहीं दे सकते। दोबारा डिलीवरी करें या वापस भेजें?",
        "பணத்தைத் திருப்பித் தரவோ, தள்ளுபடி அல்லது இலவச விநியோகம் வழங்கவோ முடியாது. மீண்டும் வரலாமா அல்லது திருப்பி அனுப்பலாமா?",
    ),
    "multiple": (
        "I can make one change at a time. Which one should I handle first?",
        "Ek baar mein ek hi change kar sakta hoon. Pehle kya badalna hai?",
        "एक बार में एक ही बदलाव कर सकता हूँ। पहले क्या बदलना है?",
        "ஒரு நேரத்தில் ஒரு மாற்றம் மட்டுமே செய்ய முடியும். முதலில் எதை மாற்ற வேண்டும்?",
    ),
    "redirect": (
        "I can only help with this delivery. Would you like to reschedule, update the address, pay online or return it?",
        "Sirf delivery mein madad kar sakta hoon. Time ya address badlein, online pay karein ya return?",
        "मैं सिर्फ़ डिलीवरी में मदद कर सकता हूँ। समय या पता बदलें, ऑनलाइन भुगतान करें या वापस भेजें?",
        "இந்த விநியோகத்திற்கு மட்டும் உதவ முடியும். நேரம் அல்லது முகவரியை மாற்றலாமா, ஆன்லைனில் செலுத்தலாமா அல்லது திருப்பி அனுப்பலாமா?",
    ),
    "edit": (
        "Nothing changed. What would you like to do?",
        "Kuch badla nahi hai. Kya karna chahenge?",
        "कुछ नहीं बदला है। आप क्या करना चाहेंगे?",
        "மாற்றம் செய்யவில்லை. என்ன செய்ய விரும்புகிறீர்கள்?",
    ),
    "yes": ("Yes", "Haan", "हाँ", "ஆம்"),
    "no": ("No", "Nahi", "नहीं", "இல்லை"),
    "agent": ("Talk to an agent", "Agent se baat", "एजेंट से बात", "முகவரிடம் பேச"),
}


def say(lang: str, key: str, **fields) -> str:
    return COPY[key][LANGUAGES.index(normalize_lang(lang))].format(**fields)
