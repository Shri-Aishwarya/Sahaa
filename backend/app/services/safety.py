"""Basic distress safety net for user messages.

This is a deliberately simple keyword check that runs on every user message,
independently of the AI model, so helpline information is shown even if the
model misses a signal. It is NOT a clinical risk assessment, will miss many
phrasings and will sometimes match harmless text. The system prompt separately
instructs the model to respond supportively and point to human help.
"""

from ..models.conversation import SafetyResource

HELPLINES: list[SafetyResource] = [
    SafetyResource(
        name="Tele-MANAS (Government of India)",
        phone="14416",
        description="Free 24x7 mental health support in Tamil, English and other languages.",
    ),
    SafetyResource(
        name="Emergency services (India)",
        phone="112",
        description="For immediate danger to life.",
    ),
]

# Lower-cased substrings. Tamil script is matched as-is (no case in Tamil).
_DISTRESS_PHRASES = (
    # English
    "kill myself",
    "end my life",
    "suicide",
    "want to die",
    "don't want to live",
    "dont want to live",
    "hurt myself",
    "self harm",
    "self-harm",
    # Tanglish (romanised Tamil)
    "sethudalam",
    "sethuralam",
    "saaganum",
    "saganum",
    "uyirai vidanum",
    "vaazha pidikkala",
    "vazha pidikala",
    # Tamil script
    "தற்கொலை",
    "சாகணும்",
    "செத்துடலாம்",
    "செத்துப் போகணும்",
    "உயிரை விடணும்",
    "வாழ பிடிக்கல",
    "வாழப் பிடிக்கவில்லை",
)

DISTRESS_FLAG = "distress_keyword"


def detect_distress(text: str) -> bool:
    """True when the message contains a listed distress phrase."""
    lowered = text.casefold()
    return any(phrase in lowered for phrase in _DISTRESS_PHRASES)
