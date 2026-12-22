"""Optional offline generation of static MP3 audio. No customer or model input."""

import ctypes as ct
from array import array
from math import pi, sin
from pathlib import Path

import espeakng_loader as es
import lameenc

PROMPTS = {
    "en": (
        "en",
        "Hello. This is Dellivery. We could not deliver your parcel. Press one to choose another delivery time in chat. Press two to speak to the delivery team. To stop messages, press zero.",
    ),
    "hinglish": (
        "hi",
        "नमस्ते। डेलिवरी से कॉल है। आपका पार्सल डिलिवर नहीं हुआ। चैट में नया टाइम चुनने के लिए एक दबाएं। टीम से बात करने के लिए दो दबाएं। मैसेज बंद करने के लिए ज़ीरो दबाएं।",
    ),
    "hi": (
        "hi",
        "नमस्ते। हम आपका सामान नहीं पहुँचा पाए। चैट में नया समय चुनने के लिए एक दबाएँ। हमारी टीम से बात करने के लिए दो दबाएँ। संदेश बंद करने के लिए शून्य दबाएँ।",
    ),
    "ta": (
        "ta",
        "வணக்கம். உங்கள் பார்சலை வழங்க முடியவில்லை. புதிய நேரத்தைத் தேர்வு செய்ய ஒன்றை அழுத்தவும். எங்கள் குழுவுடன் பேச இரண்டை அழுத்தவும். செய்திகளை நிறுத்த பூஜ்ஜியத்தை அழுத்தவும்.",
    ),
}


def render():
    library = es.load_library()
    rate = library.espeak_Initialize(2, 0, es.get_data_path().encode(), 0x8000)
    if rate <= 0:
        raise RuntimeError("Speech data unavailable")
    pcm = bytearray()

    @ct.CFUNCTYPE(ct.c_int, ct.c_void_p, ct.c_int, ct.c_void_p)
    def samples(buffer, count, events):
        if buffer and count:
            pcm.extend(ct.string_at(buffer, count * 2))
        return 0

    library.espeak_SetSynthCallback(samples)
    output = Path(__file__).resolve().parents[1] / "web" / "src" / "voice"
    output.mkdir(exist_ok=True)

    def encode(name):
        encoder = lameenc.Encoder()
        encoder.set_in_sample_rate(rate)
        encoder.set_channels(1)
        encoder.set_bit_rate(64)
        encoder.set_quality(2)
        (output / (name + ".mp3")).write_bytes(encoder.encode(bytes(pcm)) + encoder.flush())
        print(name, round(len(pcm) / 2 / rate, 1), "seconds")

    # A short, soft double chime followed by silence.
    for freq in (660, 880):
        pcm.extend(
            array(
                "h",
                (
                    int(4400 * sin(2 * pi * freq * i / rate) * sin(pi * i / (rate // 3)) ** 2)
                    for i in range(rate // 3)
                ),
            ).tobytes()
        )
    pcm.extend(bytes(4 * rate))
    encode("ring")
    for name, (lang, text) in PROMPTS.items():
        pcm.clear()
        if library.espeak_SetVoiceByName(lang.encode()):
            raise RuntimeError("Missing voice " + lang)
        library.espeak_SetParameter(1, 150, 0)
        data = text.encode()
        if library.espeak_Synth(data, len(data) + 1, 0, 1, 0, 1, None, None) or len(pcm) < rate * 6:
            raise RuntimeError("Speech generation failed")
        encode(name)
    library.espeak_Terminate()


if __name__ == "__main__":
    render()
