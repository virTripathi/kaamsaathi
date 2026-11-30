"""Deterministic + fuzzy Hindi, Hinglish, and Indian-English NLU parser."""

from datetime import timedelta
import re
from typing import Optional
from app.db import now_ist
from app.models import ExtractedSlots, IntentType, LanguageHint, LanguageUsed, NLUExtraction

WHISPER_HALLUCINATIONS = {
    "thank you",
    "thanks for watching",
    "thank you for watching",
    "please subscribe",
    "subscribe",
    "bye",
    "you",
    "subtitles by",
    "amara.org",
    "mbc",
}

DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")

DEVANAGARI_WORD_MAP = {
    "रुपये": "rupaye",
    "रुपए": "rupaye",
    "रूपये": "rupaye",
    "रुपया": "rupaye",
    "बाकी": "baaki",
    "बाक़ी": "baaki",
    "उधार": "udhaar",
    "लेने": "lene",
    "लेना": "lena",
    "देने": "dene",
    "देना": "dena",
    "दिए": "diye",
    "दिये": "diye",
    "दिया": "diya",
    "मिल": "mil",
    "गए": "gaye",
    "गये": "gaye",
    "गया": "gaya",
    "मिलना": "milna",
    "कल": "kal",
    "आज": "aaj",
    "परसों": "parso",
    "परसो": "parso",
    "सुबह": "subah",
    "दोपहर": "dopahar",
    "शाम": "shaam",
    "रात": "raat",
    "बजे": "baje",
    "कमाई": "kamai",
    "महीने": "mahine",
    "महिने": "mahine",
    "इस": "is",
    "कितनी": "kitni",
    "कितना": "kitna",
    "कितने": "kitne",
    "क्या": "kya",
    "काम": "kaam",
    "करना": "karna",
    "कर": "kar",
    "करो": "karo",
    "दो": "do",
    "दें": "den",
    "हाँ": "haan",
    "हां": "haan",
    "नहीं": "nahi",
    "नही": "nahi",
    "मत": "mat",
    "से": "se",
    "को": "ko",
    "के": "ke",
    "का": "ka",
    "की": "ki",
    "साथ": "saath",
    "घर": "ghar",
    "जाना": "jaana",
    "में": "mein",
    "और": "aur",
    "पैसे": "paise",
    "पैसा": "paisa",
    "किन": "kin",
    "किससे": "kisse",
    "किसको": "kisko",
    "मुझे": "mujhe",
    "मेरी": "meri",
    "मेरा": "mera",
    "है": "hai",
    "हैं": "hain",
    "हुई": "hui",
    "हुआ": "hua",
    "जी": "ji",
    "भाई": "bhai",
    "मैडम": "madam",
    "सर": "sir",
    "डिलीट": "delete",
    "हटाओ": "hatao",
    "कैंसिल": "cancel",
    "सेव": "save",
    "सौ": "sau",
    "हजार": "hazaar",
    "हज़ार": "hazaar",
    "एक": "ek",
    "तीन": "teen",
    "चार": "chaar",
    "पाँच": "paanch",
    "पांच": "paanch",
    "छह": "chhe",
    "सात": "saat",
    "आठ": "aath",
    "नौ": "nau",
    "दस": "das",
    "ग्यारह": "gyarah",
    "बारह": "barah",
    "डेढ़": "dedh",
    "ढाई": "dhai",
    "साढ़े": "sadhe",
    "रमेश": "ramesh",
    "सुरेश": "suresh",
    "अनीता": "anita",
    "विक्रम": "vikram",
    "मोहन": "mohan",
    "शर्मा": "sharma",
    "वर्मा": "verma",
    "मोटर": "motor",
    "किराना": "kirana",
}

_CONSONANTS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh",
    "च": "ch", "छ": "chh", "ज": "j", "झ": "jh",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "व": "v",
    "श": "sh", "ष": "sh", "स": "s", "ह": "h",
    "ड़": "r", "ढ़": "rh", "ज़": "z", "फ़": "f",
}
_VOWELS = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo",
    "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au",
}
_MATRAS = {
    "ा": "a", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo",
    "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ं": "n", "ँ": "n", "्": "",
}

NUMBER_UNITS = {
    "ek": 1, "one": 1, "do": 2, "two": 2, "teen": 3, "three": 3,
    "chaar": 4, "char": 4, "four": 4, "paanch": 5, "panch": 5, "five": 5,
    "chhe": 6, "chhah": 6, "six": 6, "saat": 7, "seven": 7,
    "aath": 8, "ath": 8, "eight": 8, "nau": 9, "nine": 9,
    "das": 10, "ten": 10, "gyarah": 11, "eleven": 11, "barah": 12, "twelve": 12,
    "pandrah": 15, "bees": 20, "pachis": 25, "pachees": 25, "tees": 30,
    "chalis": 40, "pachas": 50, "saath": 60, "sattar": 70, "assi": 80, "nabbe": 90,
}

STOP_WORDS = {
    "kal", "aaj", "parso", "today", "tomorrow", "subah", "dopahar", "shaam", "sham", "raat",
    "mujhe", "humko", "main", "mera", "meri", "mere", "aap", "aapki", "unke", "unko", "isko",
    "kitni", "kitna", "kitne", "kin", "kisse", "kisko", "kaun", "kya", "kab", "kahan",
    "is", "mahine", "month", "year", "week", "rupaye", "rupees", "rupee", "rs", "paise", "paisa",
    "baaki", "baki", "udhaar", "udhar", "pending", "earned", "kamai", "income", "earnings",
    "lene", "lena", "dene", "dena", "milna", "milne", "jaana", "jana", "kaam", "karna", "karo",
    "haan", "han", "yes", "nahi", "no", "cancel", "delete", "hatao", "save", "please", "theek",
    "hain", "hai", "tha", "the", "hui", "hua", "liye", "wala", "wali", "wale", "se", "ko",
    "ke", "ka", "ki", "ne", "saath", "sath", "ghar", "customer", "customers", "appointment",
    "appointments", "schedule", "commitments", "commitment", "payment", "payments", "entry",
    "sabhi", "all", "total", "recorded", "abhi", "baje", "am", "pm",
}


def _transliterate_devanagari_word(word: str) -> str:
    """Convert unknown Devanagari token into clean Latin phonetic spelling."""
    if word in DEVANAGARI_WORD_MAP:
        return DEVANAGARI_WORD_MAP[word]
    if not any("\u0900" <= ch <= "\u097f" for ch in word):
        return word

    out: list[str] = []
    chars = list(word)
    i = 0
    while i < len(chars):
        ch = chars[i]
        if ch in _VOWELS:
            out.append(_VOWELS[ch])
        elif ch in _CONSONANTS:
            out.append(_CONSONANTS[ch])
            nxt = chars[i + 1] if i + 1 < len(chars) else ""
            if nxt in _MATRAS:
                out.append(_MATRAS[nxt])
                i += 1
            elif nxt in _CONSONANTS or nxt in _VOWELS:
                out.append("a")
        elif ch in _MATRAS:
            out.append(_MATRAS[ch])
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def normalize_text(raw: str) -> tuple[str, bool]:
    """Normalize Devanagari + Romanized text; return (normalized_lower, had_devanagari)."""
    had_devanagari = any("\u0900" <= ch <= "\u097f" for ch in raw)
    text = raw.translate(DEVANAGARI_DIGITS)
    # Remove thousands commas inside digits (e.g. "1,250" -> "1250") before splitting punctuation
    text = re.sub(r"(?<=\d),(?=\d)", "", text)
    text = re.sub(r"[।?!,;\"'()\[\]]", " ", text)
    tokens = []
    for tok in text.split():
        mapped = _transliterate_devanagari_word(tok)
        tokens.append(mapped.lower())
    return " ".join(tokens), had_devanagari


def detect_language(raw: str, hint: LanguageHint, had_devanagari: bool) -> LanguageUsed:
    """Infer user language style for reply generation."""
    if hint in ("hinglish", "hi", "en"):
        return hint
    if had_devanagari:
        return "hi"
    lowered = raw.lower()
    hindi_markers = {
        "hai", "hain", "kal", "aaj", "subah", "shaam", "baje", "rupaye", "paise",
        "baaki", "lene", "milna", "kamai", "mahine", "haan", "nahi", "karo", "kya", "kaam",
    }
    words = set(re.findall(r"[a-z]+", lowered))
    if words & hindi_markers:
        return "hinglish"
    return "en"


def is_noise_or_hallucination(raw: str) -> bool:
    """Return True if transcript is empty, gibberish, or a known Whisper silence hallucination."""
    cleaned = re.sub(r"[^\w\s\u0900-\u097f]", "", raw).strip().lower()
    if len(cleaned) < 2:
        return True
    if cleaned in WHISPER_HALLUCINATIONS:
        return True
    if any(cleaned.startswith(h) and len(cleaned) <= len(h) + 6 for h in WHISPER_HALLUCINATIONS):
        return True
    return False


def _extract_date(norm: str) -> tuple[Optional[str], Optional[str]]:
    """Extract ISO date and spoken label from Hindi/English date tokens."""
    today = now_ist().date()
    if re.search(r"\b(parso|day after tomorrow)\b", norm):
        d = today + timedelta(days=2)
        return d.isoformat(), "day_after"
    if re.search(r"\b(kal|tomorrow)\b", norm):
        d = today + timedelta(days=1)
        return d.isoformat(), "tomorrow"
    if re.search(r"\b(aaj|today)\b", norm):
        return today.isoformat(), "today"
    return None, None


def _extract_time(norm: str) -> tuple[Optional[str], Optional[str], str]:
    """Extract 24h HH:MM time and return masked text so hours aren't misread as rupees."""
    masked = norm
    has_morning = bool(re.search(r"\b(subah|morning|am)\b", norm))
    has_afternoon = bool(re.search(r"\b(dopahar|afternoon)\b", norm))
    has_evening = bool(re.search(r"\b(shaam|sham|evening|raat|night|pm)\b", norm))

    patterns = [
        r"\b(\d{1,2})[:.](\d{2})\s*(am|pm|baje)?\b",
        r"\b(\d{1,2})\s*baje\b",
        r"\b(subah|dopahar|shaam|sham|raat)\s+(\d{1,2})(?:[:.](\d{2}))?\b",
        r"\b(\d{1,2})\s*(am|pm)\b",
        r"\bat\s+(\d{1,2})(?:[:.](\d{2}))?\b",
    ]
    for idx, pat in enumerate(patterns):
        m = re.search(pat, norm)
        if not m:
            continue
        hour = 0
        minute = 0
        suffix = ""
        if idx == 0:
            hour, minute = int(m.group(1)), int(m.group(2))
            suffix = m.group(3) or ""
        elif idx == 1:
            hour = int(m.group(1))
        elif idx == 2:
            period_word = m.group(1)
            hour = int(m.group(2))
            minute = int(m.group(3) or 0)
            if period_word in ("dopahar", "shaam", "sham", "raat"):
                suffix = "pm"
            else:
                suffix = "am"
        elif idx == 3:
            hour = int(m.group(1))
            suffix = m.group(2)
        elif idx == 4:
            hour = int(m.group(1))
            minute = int(m.group(2) or 0)

        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            continue

        if suffix == "pm" and hour < 12:
            hour += 12
        elif suffix == "am" and hour == 12:
            hour = 0
        elif not suffix:
            if (has_evening or has_afternoon) and 1 <= hour <= 11:
                hour += 12
            elif not has_morning and 1 <= hour <= 7:
                # Default trade visits between 1-7 without "subah" to daytime PM.
                hour += 12

        time_24h = f"{hour:02d}:{minute:02d}"
        masked = norm[: m.start()] + " __TIME__ " + norm[m.end() :]
        return time_24h, m.group(0).strip(), masked

    # Also support Hindi spoken hour words before "baje" (e.g. "das baje", "paanch baje")
    for word, val in NUMBER_UNITS.items():
        if 1 <= val <= 12:
            m = re.search(rf"\b{word}\s+baje\b", norm)
            if m:
                hour = val
                if (has_evening or has_afternoon) and hour < 12:
                    hour += 12
                elif not has_morning and 1 <= hour <= 7:
                    hour += 12
                masked = norm[: m.start()] + " __TIME__ " + norm[m.end() :]
                return f"{hour:02d}:00", m.group(0).strip(), masked

    return None, None, masked


def _extract_amount(masked_norm: str) -> Optional[float]:
    """Parse numeric or spoken Hindi/English rupee amount from time-masked text."""
    # Spoken Hindi compound fractions first
    if re.search(r"\bdedh\s+hazaar\b|\bdedh\s+hazar\b", masked_norm):
        return 1500.0
    if re.search(r"\bdhai\s+hazaar\b|\bdhai\s+hazar\b", masked_norm):
        return 2500.0
    if re.search(r"\bdhai\s+sau\b", masked_norm):
        return 250.0

    # Currency-explicit digits first: "₹800", "800 rupaye", "rs 1,500"
    m = re.search(r"(?:₹|rs\.?)\s*([\d,]+(?:\.\d{1,2})?)", masked_norm)
    if m:
        return float(m.group(1).replace(",", ""))
    m = re.search(r"\b([\d,]+(?:\.\d{1,2})?)\s*(?:rupaye|rupee|rupees|rs|inr)\b", masked_norm)
    if m:
        return float(m.group(1).replace(",", ""))

    # Spoken Hindi/English multipliers: "<unit> hazaar [<unit> sau]"
    hazaar_m = re.search(r"\b([a-z]+)\s+(?:hazaar|hazar|thousand)\b", masked_norm)
    sau_m = re.search(r"\b([a-z]+)\s+(?:sau|hundred)\b", masked_norm)
    total = 0.0
    if hazaar_m and hazaar_m.group(1) in NUMBER_UNITS:
        total += NUMBER_UNITS[hazaar_m.group(1)] * 1000
    if sau_m and sau_m.group(1) in NUMBER_UNITS:
        total += NUMBER_UNITS[sau_m.group(1)] * 100
    if total > 0:
        return total

    # Any remaining bare number after time has been masked out
    m = re.search(r"\b(\d[\d,]*(?:\.\d{1,2})?)\b", masked_norm)
    if m:
        return float(m.group(1).replace(",", ""))
    return None


def _extract_customer(norm: str, known_customers: list[str]) -> Optional[str]:
    """Extract customer name using known DB names first, then Indian postposition cues."""
    words = re.findall(r"[a-z]+", norm)
    # 1. Exact full-name or first-name match against existing DB customers
    for cust in known_customers:
        low_cust = cust.lower()
        first = low_cust.split()[0]
        if re.search(rf"\b{re.escape(low_cust)}\b", norm):
            return cust
        if first not in STOP_WORDS and re.search(rf"\b{re.escape(first)}\b", norm):
            return cust

    # 2. Pattern-based extraction: "<name> [ji/bhai/madam/sir] (se|ke|ko|ne)"
    cue_patterns = [
        r"\b([a-z]{3,}(?:\s+[a-z]{3,})?)\s+(?:ji|bhai|sahab|madam|sir)?\s*(?:se|ke\s+saath|ke\s+naam|ko|ne)\b",
        r"\b(?:from|with|for|meet|meeting|to)\s+([a-z]{3,}(?:\s+[a-z]{3,})?)\b",
    ]
    for pat in cue_patterns:
        for m in re.finditer(pat, norm):
            cand_tokens = [
                t for t in m.group(1).split()
                if t not in STOP_WORDS and t not in {"ji", "bhai", "sahab"}
            ]
            if cand_tokens:
                return " ".join(t.capitalize() for t in cand_tokens[:2])

    # 3. Single meaningful capitalized/non-stopword name token at start of phrase
    if words and words[0] not in STOP_WORDS and words[0] not in NUMBER_UNITS and len(words[0]) >= 3:
        return words[0].capitalize()
    return None


def parse_utterance(
    raw_text: str,
    known_customers: list[str],
    language_hint: LanguageHint = "auto",
    has_pending_confirmation: bool = False,
    awaiting_slot: Optional[str] = None,
) -> NLUExtraction:
    """Parse raw transcript into the unified NLUExtraction contract."""
    if is_noise_or_hallucination(raw_text):
        return NLUExtraction(
            transcript=raw_text.strip(),
            intent="CLARIFY",
            language_used="hinglish" if language_hint == "auto" else language_hint,  # type: ignore[arg-type]
            confidence=0.2,
            clarification_question="Aawaz saaf nahi aayi, please thoda paas bolkar dobara batayein.",
            provider="local_whisper",
        )

    norm, had_devanagari = normalize_text(raw_text)
    lang_used = detect_language(raw_text, language_hint, had_devanagari)
    date_iso, date_label = _extract_date(norm)
    time_24h, time_label, masked_norm = _extract_time(norm)
    amount = _extract_amount(masked_norm)
    customer = _extract_customer(norm, known_customers)

    slots = ExtractedSlots(
        customer_name=customer,
        amount=amount,
        date_iso=date_iso,
        date_label=date_label,
        time_24h=time_24h,
        time_label=time_label,
    )

    # Short yes/no turns when confirmation card is active
    yes_re = r"\b(haan|han|hanji|yes|yeah|yep|ok|okay|theek hai|thik hai|kar do|kardo|save|save karo|confirm|bilkul)\b"
    no_re = r"\b(nahi|nahin|no|nope|cancel|mat karo|rehndo|rehne do|stop)\b"

    if has_pending_confirmation and len(norm.split()) <= 5:
        if re.search(no_re, norm):
            return NLUExtraction(
                transcript=raw_text.strip(),
                intent="CANCEL_NO",
                slots=slots,
                language_used=lang_used,
                confidence=0.95,
                provider="local_whisper",
            )
        if re.search(yes_re, norm):
            return NLUExtraction(
                transcript=raw_text.strip(),
                intent="CONFIRM_YES",
                slots=slots,
                language_used=lang_used,
                confidence=0.95,
                provider="local_whisper",
            )

    # Slot-completion turn (e.g., user answers "800 rupaye" or "Ramesh")
    if awaiting_slot == "amount" and amount is not None and len(norm.split()) <= 4:
        return NLUExtraction(
            transcript=raw_text.strip(),
            intent="RECORD_PENDING_PAYMENT",
            slots=slots,
            language_used=lang_used,
            confidence=0.9,
            provider="local_whisper",
        )
    if awaiting_slot == "customer_name" and customer is not None and len(norm.split()) <= 4:
        return NLUExtraction(
            transcript=raw_text.strip(),
            intent="CREATE_APPOINTMENT",
            slots=slots,
            language_used=lang_used,
            confidence=0.9,
            provider="local_whisper",
        )

    # Delete / undo command
    if re.search(r"\b(delete|hatao|mitao|undo|pichla.*cancel|last.*delete|galat)\b", norm):
        return NLUExtraction(
            transcript=raw_text.strip(),
            intent="DELETE_LAST",
            slots=slots,
            language_used=lang_used,
            confidence=0.88,
            provider="local_whisper",
        )

    # Queries (read-only)
    if re.search(r"\b(kamai|earnings|income|earned|kamaya|kamaye|total earning)\b", norm):
        slots.query_scope = "today" if date_label == "today" else "month"
        return NLUExtraction(
            transcript=raw_text.strip(),
            intent="QUERY_EARNINGS",
            slots=slots,
            language_used=lang_used,
            confidence=0.92,
            provider="local_whisper",
        )

    is_question = bool(
        re.search(r"\b(kin|kisse|kisko|who|which|kya|what|list|batao|dikhao|show|kitna|kitne)\b", norm)
        or raw_text.strip().endswith("?")
    )

    if is_question and re.search(r"\b(baaki|baki|udhaar|udhar|pending|paise|owes|owe|dues|payment|payments)\b", norm):
        return NLUExtraction(
            transcript=raw_text.strip(),
            intent="QUERY_PENDING_PAYMENTS",
            slots=slots,
            language_used=lang_used,
            confidence=0.91,
            provider="local_whisper",
        )

    if is_question and re.search(r"\b(kaam|appointment|appointments|schedule|commitments|commitment|milna|jobs|visit)\b", norm):
        if slots.date_iso is None:
            slots.date_iso = now_ist().date().isoformat()
            slots.date_label = "today"
        return NLUExtraction(
            transcript=raw_text.strip(),
            intent="QUERY_SCHEDULE",
            slots=slots,
            language_used=lang_used,
            confidence=0.91,
            provider="local_whisper",
        )

    # Payment received vs pending payment (udhaar / baaki)
    if re.search(r"\b(de diye|de diya|mil gaye|mil gaya|received|paid|aaye|jama)\b", norm) and (
        amount is not None or re.search(r"\b(paise|paisa|rupaye|payment)\b", norm)
    ):
        return NLUExtraction(
            transcript=raw_text.strip(),
            intent="RECORD_PAYMENT_RECEIVED",
            slots=slots,
            language_used=lang_used,
            confidence=0.9,
            provider="local_whisper",
        )

    if re.search(r"\b(baaki|baki|udhaar|udhar|pending|lene hain|lena hai|lene hai|due|owes)\b", norm) or (
        amount is not None and re.search(r"\b(rupaye|rupees|rs|paise|paisa)\b", norm)
    ):
        return NLUExtraction(
            transcript=raw_text.strip(),
            intent="RECORD_PENDING_PAYMENT",
            slots=slots,
            language_used=lang_used,
            confidence=0.9,
            provider="local_whisper",
        )

    # Appointment booking
    if re.search(r"\b(milna|milne|appointment|schedule|visit|jaana|jana|kaam hai|book)\b", norm) or (
        date_iso is not None or time_24h is not None
    ):
        if slots.date_iso is None:
            slots.date_iso = (now_ist().date() + timedelta(days=1)).isoformat() if re.search(r"\bkal\b", norm) else now_ist().date().isoformat()
            slots.date_label = "tomorrow" if "kal" in norm else "today"
        if slots.time_24h is None:
            slots.time_24h = "10:00"
        return NLUExtraction(
            transcript=raw_text.strip(),
            intent="CREATE_APPOINTMENT",
            slots=slots,
            language_used=lang_used,
            confidence=0.88,
            provider="local_whisper",
        )

    # Standalone yes/no fallback
    if re.search(yes_re, norm) and len(norm.split()) <= 3:
        return NLUExtraction(
            transcript=raw_text.strip(),
            intent="CONFIRM_YES",
            slots=slots,
            language_used=lang_used,
            confidence=0.75,
            provider="local_whisper",
        )
    if re.search(no_re, norm) and len(norm.split()) <= 3:
        return NLUExtraction(
            transcript=raw_text.strip(),
            intent="CANCEL_NO",
            slots=slots,
            language_used=lang_used,
            confidence=0.75,
            provider="local_whisper",
        )

    return NLUExtraction(
        transcript=raw_text.strip(),
        intent="CLARIFY",
        slots=slots,
        language_used=lang_used,
        confidence=0.35,
        clarification_question=(
            "Maaf kijiye, main poori tarah samajh nahi paaya. "
            "Kya aap appointment save karna chahte hain, payment record karna hai, ya kamai poochhni hai?"
        ),
        provider="local_whisper",
    )
