"""Ultra-low-latency (<1 ms) deterministic multilingual intent parser.

Handles unambiguous Windows commands in **English, Hindi (हिन्दी), Marathi (मराठी),
and Telugu (తెలుగు)** without an LLM round-trip while still routing execution
through ``ToolRegistry`` so risk policies & HITL confirmations stay enforced.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import quote_plus

from backend.tools.windows_os import APP_LAUNCHERS

# Popular websites for instant (<5 ms) browser opening without LLM hallucination
SITE_URLS: dict[str, tuple[str, str]] = {
    "youtube": ("YouTube", "https://www.youtube.com"),
    "yt": ("YouTube", "https://www.youtube.com"),
    "gmail": ("Gmail", "https://mail.google.com"),
    "mail": ("Gmail", "https://mail.google.com"),
    "github": ("GitHub", "https://github.com"),
    "chatgpt": ("ChatGPT", "https://chatgpt.com"),
    "whatsapp": ("WhatsApp Web", "https://web.whatsapp.com"),
    "google": ("Google", "https://www.google.com"),
    "netflix": ("Netflix", "https://www.netflix.com"),
    "linkedin": ("LinkedIn", "https://www.linkedin.com"),
    "reddit": ("Reddit", "https://www.reddit.com"),
    "twitter": ("X", "https://x.com"),
    "x": ("X", "https://x.com"),
    "instagram": ("Instagram", "https://www.instagram.com"),
    "amazon": ("Amazon", "https://www.amazon.in"),
    "flipkart": ("Flipkart", "https://www.flipkart.com"),
    "maps": ("Google Maps", "https://maps.google.com"),
    "google maps": ("Google Maps", "https://maps.google.com"),
    "spotify web": ("Spotify Web", "https://open.spotify.com"),
    "prime video": ("Prime Video", "https://www.primevideo.com"),
    "amazon prime": ("Prime Video", "https://www.primevideo.com"),
    "primevideo": ("Prime Video", "https://www.primevideo.com"),
    "hotstar": ("JioHotstar", "https://www.hotstar.com"),
    "jiohotstar": ("JioHotstar", "https://www.hotstar.com"),
    "jiocinema": ("JioCinema", "https://www.jiocinema.com"),
    "sonyliv": ("SonyLIV", "https://www.sonyliv.com"),
    "zee5": ("ZEE5", "https://www.zee5.com"),
    "twitch": ("Twitch", "https://www.twitch.tv"),
    "soundcloud": ("SoundCloud", "https://soundcloud.com"),
    "crunchyroll": ("Crunchyroll", "https://www.crunchyroll.com"),
    "mx player": ("MX Player", "https://www.mxplayer.in"),
    "disney plus": ("Disney+", "https://www.hotstar.com"),
    "apple music": ("Apple Music", "https://music.apple.com"),
    "drive": ("Google Drive", "https://drive.google.com"),
    "google drive": ("Google Drive", "https://drive.google.com"),
    "docs": ("Google Docs", "https://docs.google.com"),
    "google docs": ("Google Docs", "https://docs.google.com"),
    "calendar": ("Google Calendar", "https://calendar.google.com"),
    "meet": ("Google Meet", "https://meet.google.com"),
}

_MULTILANG_SITE_MAP: dict[str, str] = {
    "यूट्यूब": "youtube",
    "युट्यूब": "youtube",
    "యూట్యూబ్": "youtube",
    "जीमेल": "gmail",
    "జిమెయిల్": "gmail",
    "गूगल": "google",
    "गुगल": "google",
    "గూగుల్": "google",
    "गिटहब": "github",
    "గిట్‌హబ్": "github",
    "व्हाट्सएप": "whatsapp",
    "व्हॉट्सॲप": "whatsapp",
    "వాట్సాప్": "whatsapp",
    "नेटफ्लिक्स": "netflix",
    "నెట్‌ఫ్లిక్స్": "netflix",
    "इंस्टाग्राम": "instagram",
    "ఇన్‌స్టాగ్రామ్": "instagram",
}

_SETTINGS_SHORTCUTS: tuple[tuple[str, str, str], ...] = (
    ("wi-fi", "wifi", "Wi-Fi settings"),
    ("wifi", "wifi", "Wi-Fi settings"),
    ("bluetooth", "bluetooth", "Bluetooth settings"),
    ("sound", "sound", "Sound settings"),
    ("audio", "sound", "Sound settings"),
    ("display", "display", "Display settings"),
    ("night light", "nightlight", "Night light"),
    ("battery", "battery", "Battery settings"),
    ("dark mode", "darkmode", "Color & theme settings"),
    ("theme", "colors", "Color & theme settings"),
    ("notification", "notifications", "Notification settings"),
    ("do not disturb", "dnd", "Do Not Disturb"),
    ("focus assist", "dnd", "Do Not Disturb"),
    ("privacy", "privacy", "Privacy settings"),
    ("windows update", "update", "Windows Update"),
)

# English patterns
_OPEN_SITE_BROWSER_RE = re.compile(
    r"^(?:please\s+)?(?:open|launch|go\s+to|visit|start)\s+(?:the\s+)?([a-z0-9\s]+?)\s+(?:on|in|using|with)\s+(?:google\s+)?(chrome|edge|browser)(?:\s+please)?[.!?]*$",
    re.IGNORECASE,
)
_OPEN_APP_AND_SITE_RE = re.compile(
    r"^(?:please\s+)?(?:open|launch)\s+(chrome|edge)\s+(?:and|then)\s+(?:open|go\s+to|visit)\s+([a-z0-9\s]+?)(?:\s+please)?[.!?]*$",
    re.IGNORECASE,
)
_YT_SEARCH_RE = re.compile(
    r"^(?:please\s+)?(?:(?:search|find|look\s+up)\s+(?:on\s+)?youtube\s+(?:for\s+)?(.+?)|play\s+(.+?)\s+on\s+youtube)(?:\s+(?:on|in)\s+(chrome|edge))?[.!?]*$",
    re.IGNORECASE,
)
_GOOGLE_SEARCH_RE = re.compile(
    r"^(?:please\s+)?(?:search\s+(?:on\s+)?google\s+(?:for\s+)?|google\s+)(.+?)(?:\s+(?:on|in)\s+(chrome|edge))?[.!?]*$",
    re.IGNORECASE,
)
_OPEN_RE = re.compile(
    r"^(?:please\s+)?(?:open|launch|start|go\s+to|visit)\s+(?:the\s+)?([a-z0-9\s-]+?)(?:\s+app|\s+website|\s+site|\s+please)?[.!?]*$",
    re.IGNORECASE,
)
_VDESK_NEW_RE = re.compile(r"^(?:please\s+)?(?:new|create(?:\s+a)?)\s+(?:virtual\s+)?desktop[.!?]*$", re.IGNORECASE)
_VDESK_NEXT_RE = re.compile(r"^(?:please\s+)?(?:next|switch\s+to\s+next)\s+(?:virtual\s+)?desktop[.!?]*$", re.IGNORECASE)
_VDESK_PREV_RE = re.compile(r"^(?:please\s+)?(?:previous|prev|last)\s+(?:virtual\s+)?desktop[.!?]*$", re.IGNORECASE)
_VDESK_CLOSE_RE = re.compile(r"^(?:please\s+)?close\s+(?:this\s+|current\s+)?(?:virtual\s+)?desktop[.!?]*$", re.IGNORECASE)
_SHOW_DESKTOP_RE = re.compile(r"^(?:please\s+)?(?:show|go\s+to|minimize\s+all(?:\s+to)?)\s+(?:the\s+)?desktop[.!?]*$", re.IGNORECASE)
_OPEN_SETTING_RE = re.compile(
    r"^(?:please\s+)?(?:open|show|go\s+to)\s+(?:the\s+)?(.+?)\s+settings?[.!?]*$|^(?:please\s+)?turn\s+(?:on|off)\s+night\s+light[.!?]*$",
    re.IGNORECASE,
)
_SET_VOL_RE = re.compile(
    r"^(?:please\s+)?(?:(?:set|increase|decrease|raise|lower|change|turn|put)\s+)?(?:the\s+)?(?:(vlc|spotify|chrome|edge|youtube)\s+)?volume\s+(?:to\s+)?(\d{1,3})\s*%?[.!?]*$",
    re.IGNORECASE,
)
_VOL_UP_RE = re.compile(
    r"^(?:please\s+)?(?:(?:increase|raise|turn\s+up|bump\s+up)\s+(?:the\s+)?volume|volume\s+up|louder)(?:\s+(?:by\s+)?(\d{1,2})\s*%?)?[.!?]*$",
    re.IGNORECASE,
)
_VOL_DOWN_RE = re.compile(
    r"^(?:please\s+)?(?:(?:decrease|lower|reduce|turn\s+down)\s+(?:the\s+)?volume|volume\s+down|quieter|softer)(?:\s+(?:by\s+)?(\d{1,2})\s*%?)?[.!?]*$",
    re.IGNORECASE,
)
_BRIGHT_UP_RE = re.compile(
    r"^(?:please\s+)?(?:(?:increase|raise|turn\s+up)\s+(?:the\s+)?brightness|brightness\s+up|brighter)(?:\s+(?:by\s+)?(\d{1,2})\s*%?)?[.!?]*$",
    re.IGNORECASE,
)
_BRIGHT_DOWN_RE = re.compile(
    r"^(?:please\s+)?(?:(?:decrease|lower|reduce|turn\s+down)\s+(?:the\s+)?brightness|brightness\s+down|dimmer)(?:\s+(?:by\s+)?(\d{1,2})\s*%?)?[.!?]*$",
    re.IGNORECASE,
)
_PLAYER_SUFFIX_RE = re.compile(
    r"\b(?:on|in|from)?\s*(spotify|vlc(?:\s+media\s+player)?|youtube|yt|chrome|edge|browser|media\s+player)\b",
    re.IGNORECASE,
)
_DURATION_RE = re.compile(
    r"(\d{1,3})\s*(?:seconds?|secs?|sec|s|minutes?|mins?|min|सेकंड|सेकंद|సెకన్లు|సెకండ్లు|मिनट|मिनिटे|నిమిషాలు)?",
    re.IGNORECASE,
)
_MEDIA_SEEK_FWD_RE = re.compile(
    r"(?:fast[\s-]?forward|skip\s+(?:ahead|forward)|seek\s+(?:ahead|forward)|jump\s+(?:ahead|forward)|forward)\b",
    re.IGNORECASE,
)
_MEDIA_SEEK_BACK_RE = re.compile(
    r"(?:rewind|skip\s+back(?:ward)?|seek\s+back(?:ward)?|jump\s+back(?:ward)?|go\s+back)\b",
    re.IGNORECASE,
)
_MEDIA_SPEED_RE = re.compile(
    r"(?:playback\s+)?speed\s+(?:to\s+)?(\d(?:\.\d{1,2})?)\s*x?",
    re.IGNORECASE,
)
_MEDIA_PAUSE_RE = re.compile(
    r"^(?:please\s+)?pause(?:\s+(?:the\s+)?(?:music|song|video|track|media|spotify|vlc(?:\s+media\s+player)?|youtube|chrome|edge|browser|media\s+player))?(?:\s+(?:on|in)\s+(?:spotify|vlc(?:\s+media\s+player)?|youtube|chrome|edge|browser))?[.!?]*$",
    re.IGNORECASE,
)
_MEDIA_PLAY_RE = re.compile(
    r"^(?:please\s+)?(?:play|resume|unpause)(?:\s+(?:the\s+)?(?:music|song|video|track|media|spotify|vlc(?:\s+media\s+player)?|youtube|chrome|edge|browser|media\s+player))?(?:\s+(?:on|in)\s+(?:spotify|vlc(?:\s+media\s+player)?|youtube|chrome|edge|browser))?[.!?]*$",
    re.IGNORECASE,
)
_MEDIA_STOP_RE = re.compile(
    r"^(?:please\s+)?stop(?:\s+(?:the\s+)?(?:music|song|video|track|media|playback|spotify|vlc(?:\s+media\s+player)?|youtube|chrome|edge|media\s+player))?(?:\s+(?:on|in)\s+(?:spotify|vlc(?:\s+media\s+player)?|youtube|chrome|edge|browser))?[.!?]*$",
    re.IGNORECASE,
)
_MEDIA_NEXT_RE = re.compile(
    r"^(?:please\s+)?(?:next|skip)(?:\s+(?:this\s+|the\s+)?(?:song|track|video|episode|media))?(?:\s+(?:on|in)\s+(?:spotify|vlc|youtube|chrome|edge|browser))?[.!?]*$",
    re.IGNORECASE,
)
_MEDIA_PREV_RE = re.compile(
    r"^(?:please\s+)?(?:previous|prev|last)(?:\s+(?:the\s+)?(?:song|track|video|episode|media))?(?:\s+(?:on|in)\s+(?:spotify|vlc|youtube|chrome|edge|browser))?[.!?]*$",
    re.IGNORECASE,
)
_MEDIA_FULLSCREEN_RE = re.compile(
    r"^(?:please\s+)?(?:toggle\s+|exit\s+|enter\s+)?full\s*screen(?:\s+(?:on|in)\s+(?:vlc|youtube|chrome|edge))?[.!?]*$",
    re.IGNORECASE,
)
_MEDIA_MUTE_PLAYER_RE = re.compile(
    r"^(?:please\s+)?(unmute|mute)\s+(?:the\s+)?(video|youtube|vlc|spotify|chrome|edge|browser|player|movie|media)[.!?]*$",
    re.IGNORECASE,
)
_STATUS_RE = re.compile(
    r"^(?:please\s+)?(?:check|what(?:'s| is)|show)\s+(?:my\s+)?(?:battery|ram|memory|cpu|system\s+status)(?:\s+(?:level|usage|status))?[.!?]*$",
    re.IGNORECASE,
)
_SCREENSHOT_RE = re.compile(
    r"^(?:please\s+)?(?:take\s+(?:a\s+|the\s+|my\s+)?|capture\s+(?:a\s+|the\s+|my\s+)?)?screenshot(?:\s+please)?[.!?]*$",
    re.IGNORECASE,
)
_LOCK_RE = re.compile(
    r"^(?:please\s+)?lock\s+(?:my\s+|the\s+)?(?:pc|laptop|computer|screen|windows)[.!?]*$",
    re.IGNORECASE,
)
_DATE_RE = re.compile(
    r"^(?:hey[,\s]+|please\s+)?(?:what(?:'s| is)\s+)?(?:today(?:'s)?\s+|the\s+)?(?:current\s+)?(?:date|day)(?:\s+and\s+\w+)?(?:\s+today)?[.!?]*$",
    re.IGNORECASE,
)
_TIME_RE = re.compile(
    r"^(?:hey[,\s]+|please\s+)?(?:what(?:'s|\s+is)?\s+)?(?:the\s+)?(?:current\s+)?time(?:\s+(?:is\s+it|right\s+now|now|and\s+\w+))?[.!?]*$",
    re.IGNORECASE,
)

# Multilingual numeric extraction (volume / brightness)
_INDIC_VOL_RE = re.compile(
    r"(?:वॉल्यूम|आवाज़|आवाज|वॉल्युम|వాల్యూమ్|శబ్దం|volume).*?(\d{1,3})",
    re.IGNORECASE,
)
_INDIC_BRIGHT_RE = re.compile(
    r"(?:ब्राइटनेस|चमक|प्रकाश|బ్రైట్‌నెస్|బ్రైట్నెస్|brightness).*?(\d{1,3})",
    re.IGNORECASE,
)

# Multilingual app names mapped to APP_LAUNCHERS keys
_MULTILANG_APP_MAP: dict[str, str] = {
    "क्रोम": "chrome",
    "క్రోమ్": "chrome",
    "नोटपैड": "notepad",
    "नोटपॅड": "notepad",
    "నోట్‌ప్యాడ్": "notepad",
    "నోట్ప్యాడ్": "notepad",
    "कैलकुलेटर": "calculator",
    "कॅल्क्युलेटर": "calculator",
    "కాలిక్యులేటర్": "calculator",
    "वीएस कोड": "vscode",
    "व्हीएस कोड": "vscode",
    "విఎస్ కోడ్": "vscode",
    "टर्मिनल": "terminal",
    "టెర్మినల్": "terminal",
    "स्पॉटिफ़ाई": "spotify",
    "स्पॉटिफाय": "spotify",
    "స్పాటిఫై": "spotify",
    "सेटिंग्स": "settings",
    "सेटिंग्ज": "settings",
    "సెట్టింగ్స్": "settings",
}

_HI_OPEN_WORDS = ("खोलो", "खोल दो", "चालू करो", "ओपन करो", "उघड", "सुरू कर", "ओपन कर")
_TE_OPEN_WORDS = ("తెరువు", "ఓపెన్ చేయి", "స్టార్ట్ చేయి", "తెరవండి")


@dataclass(slots=True, frozen=True)
class FastIntent:
    tool_name: str
    args: dict[str, Any]
    label: str
    spoken_reply: str


def _detect_script_lang(text: str) -> str:
    for ch in text:
        code = ord(ch)
        if 0x0C00 <= code <= 0x0C7F:
            return "te"
        if 0x0900 <= code <= 0x097F:
            # Explicit Marathi-only lexical cues (avoid shared words like तारीख/आवाज)
            if any(w in text for w in ("उघड", "सांगा", "आहे", "आहेत", "करा", "किती", "वेळ", "बंद कर", "आजची", "माझा", "माझी")):
                return "mr"
            if any(w in text for w in ("है", "हैं", "क्या", "की", "का", "के", "करो", "खोलो", "आज की")):
                return "hi"
            return "hi"
    return "en"


def _extract_target_player(text: str) -> str | None:
    low = text.lower()
    if any(k in low or k in text for k in ("spotify", "स्पॉटिफ़ाई", "स्पॉटिफाय", "స్పాటిఫై")):
        return "spotify"
    if any(k in low or k in text for k in ("vlc", "वीएलसी", "విఎల్‌సి", "విఎల్సి")):
        return "vlc"
    if any(k in low or k in text for k in ("youtube", "यूट्यूब", "युट्यूब", "యూట్యూబ్")):
        return "youtube"
    for site_key, normalized in (
        ("netflix", "netflix"),
        ("prime video", "prime video"),
        ("amazon prime", "prime video"),
        ("jiohotstar", "jiohotstar"),
        ("hotstar", "hotstar"),
        ("jiocinema", "jiocinema"),
        ("twitch", "twitch"),
        ("soundcloud", "soundcloud"),
        ("crunchyroll", "crunchyroll"),
        ("sonyliv", "sonyliv"),
        ("zee5", "zee5"),
        ("mx player", "mx player"),
    ):
        if site_key in low:
            return normalized
    m = _PLAYER_SUFFIX_RE.search(text)
    if m:
        val = m.group(1).lower()
        if val.startswith("vlc"):
            return "vlc"
        if val == "yt":
            return "youtube"
        return val
    return None


def _extract_seek_seconds(text: str, default: int = 10) -> int:
    m = _DURATION_RE.search(text)
    if not m:
        return default
    val = int(m.group(1))
    low = text.lower()
    if any(u in low or u in text for u in ("minute", "min", "मिनट", "मिनिटे", "నిమిష")):
        return max(1, min(600, val * 60))
    return max(1, min(600, val))


def _reply_by_lang(lang: str, en: str, hi: str, mr: str, te: str) -> str:
    return {"hi": hi, "mr": mr, "te": te}.get(lang, en)


def match_fast_intent(text: str) -> FastIntent | None:
    """Return a validated ``FastIntent`` for unambiguous EN/HI/MR/TE OS commands."""
    cleaned = text.strip()
    if not cleaned or len(cleaned) > 120:
        return None

    low = cleaned.lower()
    lang = _detect_script_lang(cleaned)

    # --- Mute / Unmute specific player (VLC / YouTube / Spotify / Chrome / Video) before system mute ---
    m = _MEDIA_MUTE_PLAYER_RE.match(cleaned)
    if m:
        verb = m.group(1).lower()
        raw_tgt = m.group(2).lower()
        tgt = None if raw_tgt in ("video", "player", "movie", "media") else _extract_target_player(cleaned)
        act = "mute_off" if verb == "unmute" else "mute_on"
        label_verb = "Unmute" if verb == "unmute" else "Mute"
        return FastIntent(
            "media_control",
            {"action": act, "target_app": tgt},
            f"{label_verb} {tgt.upper() if tgt == 'vlc' else (tgt.title() if tgt else 'player')}",
            "Unmuted player." if verb == "unmute" else "Muted player.",
        )

    # --- Mute / Unmute (EN + HI/MR/TE) ---
    if re.match(r"^(?:please\s+)?(?:unmute)(?:\s+(?:the\s+)?(?:audio|sound|volume|speakers?))?[.!?]*$", cleaned, re.IGNORECASE) or any(
        w in low for w in ("अनम्यूट", "आवाज सुरू", "ఆన్‌మ్యూట్", "అన్‌మ్యూట్")
    ):
        return FastIntent(
            "set_mute",
            {"muted": False},
            "Unmuting audio…",
            _reply_by_lang(lang, "Unmuted.", "अनम्यूट किया।", "अनम्यूट केले.", "అన్‌మ్యూట్ చేశాను."),
        )
    if re.match(r"^(?:please\s+)?(?:mute)(?:\s+(?:the\s+)?(?:audio|sound|volume|speakers?))?[.!?]*$", cleaned, re.IGNORECASE) or any(
        w in low for w in ("म्यूट", "म्युट", "आवाज बंद", "మ్యూట్")
    ):
        return FastIntent(
            "set_mute",
            {"muted": True},
            "Muting audio…",
            _reply_by_lang(lang, "Muted.", "म्यूट किया।", "म्यूट केले.", "మ్యూట్ చేశాను."),
        )

    # --- Relative Volume Up / Down (EN + HI/MR/TE) ---
    m = _VOL_UP_RE.match(cleaned)
    if m or any(w in cleaned for w in ("आवाज बढ़ा", "वॉल्यूम बढ़ा", "आवाज वाढवा", "వాల్యూమ్ పెంచు", "శబ్దం పెంచు")):
        delta = int(m.group(1)) if (m and m.group(1)) else 10
        return FastIntent(
            "adjust_volume",
            {"delta_percent": abs(delta)},
            f"Volume +{abs(delta)}%",
            _reply_by_lang(lang, "Volume increased.", "आवाज बढ़ा दी।", "आवाज वाढवला.", "వాల్యూమ్ పెంచాను."),
        )
    m = _VOL_DOWN_RE.match(cleaned)
    if m or any(w in cleaned for w in ("आवाज कम", "वॉल्यूम कम", "आवाज कमी", "వాల్యూమ్ తగ్గించు", "శబ్దం తగ్గించు")):
        delta = int(m.group(1)) if (m and m.group(1)) else 10
        return FastIntent(
            "adjust_volume",
            {"delta_percent": -abs(delta)},
            f"Volume -{abs(delta)}%",
            _reply_by_lang(lang, "Volume decreased.", "आवाज कम कर दी।", "आवाज कमी केला.", "వాల్యూమ్ తగ్గించాను."),
        )

    # --- Absolute Volume (system or per-app like "increase VLC volume to 80%") ---
    m = _SET_VOL_RE.match(cleaned) or (_INDIC_VOL_RE.search(cleaned) if lang != "en" else None)
    if m:
        if m.lastindex and m.lastindex >= 2:
            app_target = (m.group(1) or "").strip().lower() or None
            level = max(0, min(100, int(m.group(2))))
        else:
            app_target = None
            level = max(0, min(100, int(m.group(1))))
        if app_target:
            return FastIntent(
                "set_app_volume",
                {"app_name": app_target, "level_percent": level},
                f"{app_target.upper() if app_target == 'vlc' else app_target.title()} vol → {level}%",
                f"{app_target.upper() if app_target == 'vlc' else app_target.title()} volume set to {level}%.",
            )
        return FastIntent(
            "set_volume",
            {"level_percent": level},
            f"Volume → {level}%",
            _reply_by_lang(
                lang,
                f"Volume set to {level}%.",
                f"वॉल्यूम {level} प्रतिशत किया।",
                f"आवाज {level} टक्के केला.",
                f"వాల్యూమ్ {level} శాతం పెట్టాను.",
            ),
        )

    # --- Relative Brightness ---
    m = _BRIGHT_UP_RE.match(cleaned)
    if m:
        delta = int(m.group(1)) if m.group(1) else 15
        return FastIntent("adjust_brightness", {"delta_percent": abs(delta)}, f"Brightness +{abs(delta)}%", "Brightness increased.")
    m = _BRIGHT_DOWN_RE.match(cleaned)
    if m:
        delta = int(m.group(1)) if m.group(1) else 15
        return FastIntent("adjust_brightness", {"delta_percent": -abs(delta)}, f"Brightness -{abs(delta)}%", "Brightness decreased.")

    # --- Absolute Brightness (accepts "decrease brightness to 10%", "set brightness to 40%", etc.) ---
    m = re.match(
        r"^(?:please\s+)?(?:(?:set|increase|decrease|raise|lower|change|turn|put)\s+)?(?:the\s+)?brightness\s+(?:to\s+)?(\d{1,3})\s*%?[.!?]*$",
        cleaned,
        re.IGNORECASE,
    ) or (_INDIC_BRIGHT_RE.search(cleaned) if lang != "en" else None)
    if m:
        pct = max(0, min(100, int(m.group(1))))
        return FastIntent(
            "set_brightness",
            {"percent": pct},
            f"Brightness → {pct}%",
            _reply_by_lang(
                lang,
                f"Brightness set to {pct}%.",
                f"ब्राइटनेस {pct} प्रतिशत की।",
                f"ब्राइटनेस {pct} टक्के केला.",
                f"బ్రైట్‌నెస్ {pct} శాతం పెట్టాను.",
            ),
        )

    # --- Media Seek Forward / Fast-Forward (EN + HI/MR/TE) ---
    if _MEDIA_SEEK_FWD_RE.search(cleaned) or any(
        w in cleaned for w in ("आगे बढ़ाओ", "आगे करो", "फॉरवर्ड", "पुढे करा", "पुढे घ्या", "ముందుకు జరప", "ఫాస్ట్ ఫార్వర్డ్")
    ):
        secs = _extract_seek_seconds(cleaned, default=10)
        tgt = _extract_target_player(cleaned)
        return FastIntent(
            "media_control",
            {"action": "seek_forward", "seconds": secs, "target_app": tgt},
            f"Forward +{secs}s{f' ({tgt.title()})' if tgt else ''}",
            _reply_by_lang(
                lang,
                f"Skipped forward {secs} seconds.",
                f"{secs} सेकंड आगे बढ़ाया।",
                f"{secs} सेकंद पुढे केले.",
                f"{secs} సెకన్లు ముందుకు జరిపాను.",
            ),
        )

    # --- Media Rewind / Seek Back (EN + HI/MR/TE) ---
    if _MEDIA_SEEK_BACK_RE.search(cleaned) or any(
        w in cleaned for w in ("पीछे करो", "पीछे लो", "रिवाइंड", "मागे घ्या", "मागे करा", "వెనక్కి జరప", "రివైండ్")
    ):
        secs = _extract_seek_seconds(cleaned, default=10)
        tgt = _extract_target_player(cleaned)
        return FastIntent(
            "media_control",
            {"action": "seek_backward", "seconds": secs, "target_app": tgt},
            f"Rewind -{secs}s{f' ({tgt.title()})' if tgt else ''}",
            _reply_by_lang(
                lang,
                f"Rewound {secs} seconds.",
                f"{secs} सेकंड पीछे किया।",
                f"{secs} सेकंद मागे घेतले.",
                f"{secs} సెకన్లు వెనక్కి జరిపాను.",
            ),
        )

    # --- Media Playback Speed ---
    m = _MEDIA_SPEED_RE.search(cleaned)
    if m:
        rate = max(0.25, min(3.0, float(m.group(1))))
        tgt = _extract_target_player(cleaned)
        return FastIntent(
            "media_control",
            {"action": "set_speed", "playback_rate": rate, "target_app": tgt},
            f"Speed → {rate}×",
            f"Playback speed set to {rate}x.",
        )

    # --- Media Fullscreen ---
    if _MEDIA_FULLSCREEN_RE.match(cleaned):
        tgt = _extract_target_player(cleaned)
        return FastIntent("media_control", {"action": "fullscreen", "target_app": tgt}, "Toggle fullscreen", "Toggled fullscreen.")

    # --- Media Transport (Play / Pause / Stop / Next / Prev, app-aware) ---
    if _MEDIA_PAUSE_RE.match(cleaned) or any(
        w in cleaned for w in ("गाना रोको", "वीडियो रोको", "पॉज", "गाणे थांबवा", "పాట ఆపు", "వీడియో ఆపు", "పాజ్")
    ):
        tgt = _extract_target_player(cleaned)
        return FastIntent(
            "media_control",
            {"action": "pause", "target_app": tgt},
            f"Pause{f' {tgt.title()}' if tgt else ''}",
            _reply_by_lang(lang, "Paused.", "रोक दिया।", "थांबवले.", "ఆపాను."),
        )
    if _MEDIA_STOP_RE.match(cleaned):
        tgt = _extract_target_player(cleaned)
        return FastIntent(
            "media_control",
            {"action": "stop", "target_app": tgt},
            f"Stop{f' {tgt.title()}' if tgt else ''}",
            _reply_by_lang(lang, "Stopped.", "बंद किया।", "थांबवले.", "ఆపాను."),
        )
    if _MEDIA_PLAY_RE.match(cleaned) or any(
        w in cleaned for w in ("गाना चलाओ", "वीडियो चलाओ", "प्ले करो", "गाणे सुरू करा", "गाणे लावा", "పాట పెట్టు", "ప్లే చేయి")
    ):
        tgt = _extract_target_player(cleaned)
        return FastIntent(
            "media_control",
            {"action": "play", "target_app": tgt},
            f"Play{f' {tgt.title()}' if tgt else ''}",
            _reply_by_lang(lang, "Playing.", "चला दिया।", "सुरू केले.", "ప్లే చేశాను."),
        )
    if _MEDIA_NEXT_RE.match(cleaned) or any(
        w in cleaned for w in ("अगला गाना", "अगला वीडियो", "नेक्स्ट", "पुढचे गाणे", "पुढचा व्हिडिओ", "తదుపరి పాట", "తదుపరి వీడియో")
    ):
        tgt = _extract_target_player(cleaned)
        return FastIntent(
            "media_control",
            {"action": "next", "target_app": tgt},
            f"Next{f' ({tgt.title()})' if tgt else ''}",
            _reply_by_lang(lang, "Skipped to next.", "अगला चलाया।", "पुढचे लावले.", "తదుపరి పాట పెట్టాను."),
        )
    if _MEDIA_PREV_RE.match(cleaned) or any(
        w in cleaned for w in ("पिछला गाना", "पिछला वीडियो", "मागील गाणे", "मागील व्हिडिओ", "మునుపటి పాట", "మునుపటి వీడియో")
    ):
        tgt = _extract_target_player(cleaned)
        return FastIntent(
            "media_control",
            {"action": "previous", "target_app": tgt},
            f"Previous{f' ({tgt.title()})' if tgt else ''}",
            _reply_by_lang(lang, "Previous track.", "पिछला चलाया।", "मागील लावले.", "మునుపటి పాట పెట్టాను."),
        )

    # --- YouTube Play Direct vs Search / Google Search (EN, optionally targeting Chrome/Edge) ---
    m = _YT_SEARCH_RE.match(cleaned)
    if m:
        is_play = bool(m.group(2))
        query = (m.group(1) or m.group(2) or "").strip()
        browser = (m.group(3) or "default").lower()
        if query:
            if is_play:
                return FastIntent(
                    "play_youtube",
                    {"query": query, "browser": browser},
                    f"Playing {query[:36]}…",
                    f"Playing {query} on YouTube.",
                )
            url = f"https://www.youtube.com/results?search_query={quote_plus(query)}"
            return FastIntent(
                "open_url",
                {"url": url, "browser": browser},
                f"YouTube: {query[:36]}",
                f"Searching YouTube for {query}.",
            )

    m = _GOOGLE_SEARCH_RE.match(cleaned)
    if m:
        query = (m.group(1) or "").strip()
        browser = (m.group(2) or "default").lower()
        if query:
            url = f"https://www.google.com/search?q={quote_plus(query)}"
            return FastIntent(
                "open_url",
                {"url": url, "browser": browser},
                f"Google: {query[:36]}",
                f"Searching Google for {query}.",
            )

    # --- Open Website on Specific Browser (e.g., "open YouTube on Chrome") ---
    m = _OPEN_SITE_BROWSER_RE.match(cleaned)
    if m:
        raw_site = m.group(1).strip().lower()
        raw_browser = m.group(2).strip().lower()
        browser = raw_browser if raw_browser in ("chrome", "edge") else "default"
        if raw_site in SITE_URLS:
            display, url = SITE_URLS[raw_site]
            b_label = f" in {browser.title()}" if browser != "default" else ""
            return FastIntent(
                "open_url",
                {"url": url, "browser": browser},
                f"Opening {display}{b_label}…",
                f"Opening {display}{b_label}.",
            )

    m = _OPEN_APP_AND_SITE_RE.match(cleaned)
    if m:
        browser = m.group(1).strip().lower()
        raw_site = m.group(2).strip().lower()
        if raw_site in SITE_URLS:
            display, url = SITE_URLS[raw_site]
            return FastIntent(
                "open_url",
                {"url": url, "browser": browser},
                f"Opening {display} in {browser.title()}…",
                f"Opening {display} in {browser.title()}.",
            )

    # --- Virtual Desktops ---
    if _VDESK_NEW_RE.match(cleaned):
        return FastIntent("virtual_desktop", {"action": "new"}, "New virtual desktop", "Created a new desktop.")
    if _VDESK_NEXT_RE.match(cleaned):
        return FastIntent("virtual_desktop", {"action": "next"}, "Next virtual desktop", "Switched to next desktop.")
    if _VDESK_PREV_RE.match(cleaned):
        return FastIntent("virtual_desktop", {"action": "previous"}, "Previous virtual desktop", "Switched to previous desktop.")
    if _VDESK_CLOSE_RE.match(cleaned):
        return FastIntent("virtual_desktop", {"action": "close"}, "Closing virtual desktop", "Closed virtual desktop.")
    if _SHOW_DESKTOP_RE.match(cleaned):
        return FastIntent("virtual_desktop", {"action": "show_desktop"}, "Showing desktop", "Showing desktop.")

    # --- Windows Settings Shortcuts (ms-settings:*) ---
    m = _OPEN_SETTING_RE.match(cleaned)
    if m:
        if "night light" in low:
            return FastIntent("open_system_setting", {"page": "nightlight"}, "Opening Night light…", "Opening Night light settings.")
        target = (m.group(1) or "").strip().lower()
        for phrase, page_key, label in _SETTINGS_SHORTCUTS:
            if phrase in target:
                return FastIntent("open_system_setting", {"page": page_key}, f"Opening {label}…", f"Opening {label}.")

    # Strip conversational wake/filler prefixes (e.g. "Okay, let's do it. Amma, send hi...")
    cleaned = re.sub(
        r"^(?:(?:okay|ok|alright|sure|yes|yeah|well|please)[,.\s]+)*(?:(?:let'?s\s+do\s+it|go\s+ahead)[,.\s]+)*(?:(?:hey|ok|okay|hi)\s+)?(?:mama|amma|ma+ma)[,.\s]+",
        "",
        cleaned,
        flags=re.IGNORECASE,
    ).strip()

    # --- WhatsApp Windows Desktop (messages & voice/video calls) ---
    # Form A: "send <msg> to <name> on/upon/in/via whatsapp"
    m = re.match(
        r"^(?:please\s+)?(?:send|text|message)\s+(?:a\s+(?:msg|message)\s+)?(.+?)\s+to\s+(.+?)\s+(?:on|upon|in|via|using|through)\s+whatsapp(?:\s+please)?[.!?]*$",
        cleaned,
        re.IGNORECASE,
    )
    if m:
        body, tgt = m.group(1).strip(), m.group(2).strip()
        if body and tgt:
            return FastIntent(
                "whatsapp_message",
                {"target": tgt, "body": body, "auto_send": True},
                f"WhatsApp → {tgt}…",
                f"Sending WhatsApp message to {tgt}.",
            )
    # Form B: "send whatsapp message to <name> saying <msg>" / "whatsapp <name> saying <msg>"
    m = re.match(
        r"^(?:please\s+)?(?:send\s+(?:a\s+)?whatsapp(?:\s+(?:message|msg|text))?\s+to|whatsapp(?:\s+message)?\s+to|message\s+|text\s+)(.+?)\s+(?:(?:on|upon|in|via|using)\s+whatsapp\s+)?(?:saying|that|:)\s+(.+?)(?:\s+(?:on|upon|in|via|using)\s+whatsapp)?[.!?]*$",
        cleaned,
        re.IGNORECASE,
    )
    if m and "whatsapp" in cleaned.lower():
        tgt, body = m.group(1).strip(), m.group(2).strip()
        return FastIntent(
            "whatsapp_message",
            {"target": tgt, "body": body, "auto_send": True},
            f"WhatsApp → {tgt}…",
            f"Sending WhatsApp message to {tgt}.",
        )
    # Form C: "call <name> on/upon/in/via whatsapp" / "video call <name> on whatsapp" / "whatsapp call <name>"
    m = re.match(
        r"^(?:please\s+)?(?:(video)\s+)?(?:whatsapp\s+call|call\s+(.+?)\s+(?:on|upon|in|via|using|through)\s+whatsapp)(?:\s+(.+?))?[.!?]*$",
        cleaned,
        re.IGNORECASE,
    )
    if m:
        is_video = bool(m.group(1))
        tgt = (m.group(2) or m.group(3) or "").strip()
        if tgt:
            return FastIntent(
                "whatsapp_call",
                {"target": tgt, "video": is_video},
                f"WhatsApp {'Video' if is_video else 'Call'} → {tgt}…",
                f"{'Video calling' if is_video else 'Calling'} {tgt} on WhatsApp.",
            )

    # --- Phone Link (Android & iPhone calls / SMS / app) ---
    if re.match(r"^(?:please\s+)?(?:open|launch|show)\s+(?:my\s+)?phone(?:\s+link)?[.!?]*$", cleaned, re.IGNORECASE):
        return FastIntent("open_phone_link", {}, "Opening Phone Link…", "Opening Phone Link.")
    m = re.match(
        r"^(?:please\s+)?(?:text|sms|message)\s+(.+?)\s+(?:saying|that|:)\s+(.+?)[.!?]*$",
        cleaned,
        re.IGNORECASE,
    )
    if m and "whatsapp" not in cleaned.lower():
        tgt, body = m.group(1).strip(), m.group(2).strip()
        return FastIntent("phone_sms", {"target": tgt, "body": body}, f"Texting {tgt}…", f"Opening message to {tgt}.")
    m = re.match(r"^(?:please\s+)?call\s+([\+\d\s\-()a-zA-Z]{2,40})[.!?]*$", cleaned, re.IGNORECASE)
    if m and "whatsapp" not in cleaned.lower():
        tgt = m.group(1).strip()
        if tgt.lower() not in ("it", "me", "back", "now"):
            return FastIntent("phone_call", {"target": tgt}, f"Calling {tgt}…", f"Opening Phone Link to call {tgt}.")
    if re.match(r"^(?:please\s+)?call[.!?]*$", cleaned, re.IGNORECASE):
        return FastIntent("open_phone_link", {}, "Opening Phone Link…", "Opening Phone Link.")

    # --- Open Site or App (EN) ---
    m = _OPEN_RE.match(cleaned)
    if m:
        raw_target = m.group(1).strip().lower()
        if raw_target in SITE_URLS:
            display, url = SITE_URLS[raw_target]
            return FastIntent(
                "open_url",
                {"url": url, "browser": "default"},
                f"Opening {display}…",
                f"Opening {display}.",
            )
        if raw_target in APP_LAUNCHERS:
            display = {
                "vscode": "VS Code",
                "vs code": "VS Code",
                "cmd": "Command Prompt",
            }.get(raw_target, raw_target.title())
            return FastIntent(
                "open_app",
                {"app_name": raw_target},
                f"Opening {display}…",
                f"Opening {display}.",
            )

    # --- Open Site or App (HI / MR / TE) ---
    if lang != "en" and any(w in cleaned for w in _HI_OPEN_WORDS + _TE_OPEN_WORDS):
        browser = "chrome" if any(b in cleaned or b in low for b in ("chrome", "क्रोम", "క్రోమ్")) else ("edge" if "edge" in low else "default")
        for local_site, site_key in _MULTILANG_SITE_MAP.items():
            if local_site in cleaned:
                display, url = SITE_URLS[site_key]
                return FastIntent(
                    "open_url",
                    {"url": url, "browser": browser},
                    f"Opening {display}…",
                    _reply_by_lang(
                        lang,
                        f"Opening {display}.",
                        f"{local_site} खोल रही हूँ।",
                        f"{local_site} उघडत आहे.",
                        f"{local_site} తెరుస్తున్నాను.",
                    ),
                )
        for site_key, (display, url) in SITE_URLS.items():
            if len(site_key) >= 4 and site_key in low:
                return FastIntent(
                    "open_url",
                    {"url": url, "browser": browser},
                    f"Opening {display}…",
                    _reply_by_lang(
                        lang,
                        f"Opening {display}.",
                        f"{display} खोल रही हूँ।",
                        f"{display} उघडत आहे.",
                        f"{display} తెరుస్తున్నాను.",
                    ),
                )
        for local_name, key in _MULTILANG_APP_MAP.items():
            if local_name in cleaned:
                return FastIntent(
                    "open_app",
                    {"app_name": key},
                    f"Opening {key.title()}…",
                    _reply_by_lang(
                        lang,
                        f"Opening {key.title()}.",
                        f"{local_name} खोल रही हूँ।",
                        f"{local_name} उघडत आहे.",
                        f"{local_name} తెరుస్తున్నాను.",
                    ),
                )
        for key in APP_LAUNCHERS:
            if key in low:
                return FastIntent(
                    "open_app",
                    {"app_name": key},
                    f"Opening {key.title()}…",
                    _reply_by_lang(
                        lang,
                        f"Opening {key.title()}.",
                        f"{key} खोल रही हूँ।",
                        f"{key} उघडत आहे.",
                        f"{key} తెరుస్తున్నాను.",
                    ),
                )

    # --- System Status / Battery ---
    if _STATUS_RE.match(cleaned) or any(w in cleaned for w in ("बैटरी", "बॅटरी", "బ్యాటరీ")):
        return FastIntent(
            "get_system_status",
            {},
            "Checking system status…",
            _reply_by_lang(lang, "Checking status.", "स्टेटस देख रही हूँ।", "स्टेटस पाहत आहे.", "స్టేటస్ చూస్తున్నాను."),
        )

    # --- Screenshot ---
    if _SCREENSHOT_RE.match(cleaned) or any(w in cleaned for w in ("स्क्रीनशॉट", "स्क्रीनशॉट", "స్క్రీన్‌షాట్", "స్క్రీన్ షాట్")):
        return FastIntent(
            "capture_screen",
            {"monitor_index": 1, "copy_to_clipboard": True},
            "Screenshot → Clipboard…",
            _reply_by_lang(
                lang,
                "Screenshot copied to clipboard.",
                "स्क्रीनशॉट क्लिपबोर्ड पर कॉपी हो गया।",
                "स्क्रीनशॉट क्लिपबोर्डवर कॉपी झाला.",
                "స్క్రీన్‌షాట్ క్లిప్‌బోర్డ్‌లో కాపీ అయింది.",
            ),
        )

    # --- Lock ---
    if _LOCK_RE.match(cleaned):
        return FastIntent(
            "system_power",
            {"action": "lock"},
            "Locking Windows…",
            "Locking your PC.",
        )

    # --- Date / Time (EN + HI/MR/TE) ---
    if _DATE_RE.match(cleaned) or any(w in cleaned for w in ("तारीख", "आज की तारीख", "आजची तारीख", "తేదీ", "ఈరోజు తేదీ")):
        now = datetime.now()
        return FastIntent(
            "get_date",
            {},
            "Checking date…",
            _reply_by_lang(
                lang,
                f"Today is {now.strftime('%A, %B')} {now.day}, {now.year}.",
                f"आज {now.day} {now.strftime('%B')} {now.year} है।",
                f"आज {now.day} {now.strftime('%B')} {now.year} आहे.",
                f"ఈరోజు {now.strftime('%B')} {now.day}, {now.year}.",
            ),
        )

    if _TIME_RE.match(cleaned) or any(w in cleaned for w in ("क्या टाइम", "समय क्या", "किती वाजले", "वेळ काय", "సమయం ఎంత", "టైమ్ ఎంత")):
        now = datetime.now()
        t_str = now.strftime("%I:%M %p").lstrip("0")
        return FastIntent(
            "get_time",
            {},
            "Checking time…",
            _reply_by_lang(
                lang,
                f"It's {t_str}.",
                f"अभी {t_str} हुए हैं।",
                f"आता {t_str} झाले आहेत.",
                f"ఇప్పుడు సమయం {t_str}.",
            ),
        )

    return None


def match_fast_intents(text: str) -> list[FastIntent]:
    """Match single or compound OS commands (e.g. 'unmute VLC and increase volume to 80%')."""
    single = match_fast_intent(text)
    if single is not None:
        return [single]

    cleaned = text.strip().rstrip(".!?")
    # Strip garbled leading filler word before unmute/mute (e.g. "Increase Unmute VLC and ...")
    cleaned = re.sub(r"^(?:increase|decrease|please)\s+(?=(?:un)?mute\b)", "", cleaned, flags=re.IGNORECASE)
    parts = [p.strip() for p in re.split(r"\s+(?:and|then)\s+|,\s+", cleaned, flags=re.IGNORECASE) if p.strip()]
    if len(parts) < 2:
        # Retry single after stripping leading filler
        retry = match_fast_intent(cleaned)
        return [retry] if retry is not None else []

    out: list[FastIntent] = []
    for part in parts[:4]:
        fi = match_fast_intent(part)
        if fi is None:
            return []
        out.append(fi)
    return out
