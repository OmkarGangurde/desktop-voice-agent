"""High-accuracy phonetic & multilingual wake-word gate for 'Mama'.

Matches 'Mama' (plus common Whisper phonetic spellings and Devanagari/Telugu
transliterations) like 'OK Google' or 'Hey Siri' with strict token boundaries
so repeated-syllable hallucinations ('మామామామా.') and unrelated speech never
trigger the assistant.
"""

from __future__ import annotations

import re

_WAKE_TOKEN = r"(?:mama|maama|mamma|momma|moma|mahma|ma-ma|mamaa|mapa|mami|mummy|मामा|ममा|मामी|మామా|మామ)"
_GREETING = r"(?:hey|ok|okay|hi|hello|yo|arey|अरे|हे|ओके|హే|ఓకే)"

# Strict end boundary: must be end-of-string or punctuation/whitespace (never 'మామామా' or 'mamacita')
_ONLY_WAKE_RE = re.compile(
    rf"^\s*(?:{_GREETING}[\s,]+)*{_WAKE_TOKEN}[\s,.:!?;\-]*$",
    re.IGNORECASE,
)

_WAKE_PREFIX_RE = re.compile(
    rf"^\s*(?:{_GREETING}[\s,]+)*{_WAKE_TOKEN}(?:[\s,.:!?;\-]+)",
    re.IGNORECASE,
)

# Catch 'mama' spoken right after 1 short filler word (e.g. "uh mama open chrome")
_WAKE_NEAR_START_RE = re.compile(
    rf"^\s*(?:\S+[\s,]+){{0,1}}{_WAKE_TOKEN}(?:[\s,.:!?;\-]+)",
    re.IGNORECASE,
)

# Guard against Whisper repeating the wake word in a noisy loop ("mama mama mama")
_REPEAT_WAKE_RE = re.compile(
    rf"^(?:{_WAKE_TOKEN}[\s,.:!?;\-]*){{2,}}$",
    re.IGNORECASE,
)


def extract_wake_command(text: str, *, in_follow_up_window: bool = False) -> tuple[bool, str]:
    """Check whether an utterance invokes 'Mama'.

    Returns ``(activated, command_text)``:
    - If ``in_follow_up_window`` is True (within follow-up seconds of Mama's
      last reply), any non-empty text passes through without repeating 'Mama'.
    - If only 'Mama' is spoken, returns ``(True, "")`` so callers can respond
      with a crisp listening cue and open the follow-up window.
    - Otherwise returns ``(False, "")`` and ignores background chatter.
    """
    cleaned = text.strip()
    if not cleaned:
        return False, ""

    # Reject hallucinated repeated-syllable loops ("mama mama mama", "మామామా.")
    if _REPEAT_WAKE_RE.match(cleaned):
        return False, ""

    if _ONLY_WAKE_RE.match(cleaned):
        return True, ""

    m = _WAKE_PREFIX_RE.match(cleaned)
    if m:
        rest = cleaned[m.end() :].strip()
        if _REPEAT_WAKE_RE.match(rest):
            return False, ""
        return True, rest

    m2 = _WAKE_NEAR_START_RE.match(cleaned)
    if m2:
        rest = cleaned[m2.end() :].strip()
        if _REPEAT_WAKE_RE.match(rest):
            return False, ""
        return True, rest

    # Short utterance ending with 'Mama' (e.g. "hey there mama" / "are you there mama")
    if len(cleaned.split()) <= 5 and re.search(rf"(?:[\s,]+){_WAKE_TOKEN}[\s,.:!?;\-]*$", cleaned, re.IGNORECASE):
        return True, ""

    if in_follow_up_window:
        return True, cleaned

    return False, ""
