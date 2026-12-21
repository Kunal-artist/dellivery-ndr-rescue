"""Local character n-gram classifier for routing ambiguous paraphrases.

No service calls, conversation history, phone numbers, or address turns. The model
can suggest a flow or escalate. It cannot confirm a proposal or trigger a write.
"""

import math
import os
import re
from collections import Counter


EXAMPLES = {
    "reattempt": (
        "try delivering again",
        "redeliver my package",
        "pick a different time",
        "bring the courier back later",
        "choose another delivery day",
        "dobara bhejo",
        "phir se aana",
        "बाद में आइए",
        "फिर से भेजें",
        "மீண்டும் வரவும்",
    ),
    "prepaid": (
        "share a link to make payment",
        "switch to digital payment",
        "how to pay by card",
        "can I settle the amount electronically",
        "paisa online bhejunga",
        "पैसे ऑनलाइन दूंगा",
        "இணைப்பு மூலம் பணம் செலுத்த",
    ),
    "handoff": (
        "transfer me to customer care",
        "connect me to helpdesk",
        "somebody please call",
        "human customer service",
        "mujhe kisi se baat karni",
        "किसी से बात कराएं",
        "உதவி தேவை",
    ),
}


def vector(text):
    padded = f" {text} "
    grams = Counter(padded[i : i + k] for k in (3, 4) for i in range(len(padded) - k + 1))
    norm = math.sqrt(sum(n * n for n in grams.values())) or 1
    return {key: value / norm for key, value in grams.items()}


INDEX = {label: [vector(s) for s in examples] for label, examples in EXAMPLES.items()}
# Vocabulary projection keeps unknown words and customer identifiers out of inference.
VOCAB = {s for examples in EXAMPLES.values() for item in examples for s in item.split()}


def classify(text: str) -> str | None:
    if os.getenv("DISABLE_INTENT_MODEL") == "1" or re.search(r"\d|[@:/]", text):
        return None
    words = [s for s in text.split() if s in VOCAB]
    if len(words) < 2:
        return None
    query = vector(" ".join(words))
    scores = sorted(
        (max(sum(v * q.get(k, 0) for k, v in query.items()) for q in examples), label)
        for label, examples in INDEX.items()
    )
    best, label = scores[-1]
    if best >= 0.53 and best - scores[-2][0] >= 0.15:
        return label
    return None
