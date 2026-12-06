"""Parse customer-stated booking preferences without changing booking state."""

import re
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from chatbot.conversation.language import normalize_phone_numbers, unaccent

LOCAL_ZONE = ZoneInfo("Asia/Ho_Chi_Minh")


def local_today(timezone_name: str | None = None) -> date:
    """Use the shop-facing local date for relative customer requests."""
    tz = LOCAL_ZONE
    if timezone_name:
        try:
            tz = ZoneInfo(timezone_name)
        except Exception:
            tz = LOCAL_ZONE
    return datetime.now(tz).date()


_WEEKDAY_MAP: dict[str, int] = {
    "thu hai": 0, "thu 2": 0, "monday": 0,
    "thu ba": 1, "thu 3": 1, "tuesday": 1,
    "thu tu": 2, "thu 4": 2, "wednesday": 2,
    "thu nam": 3, "thu 5": 3, "thursday": 3,
    "thu sau": 4, "thu 6": 4, "friday": 4,
    "thu bay": 5, "thu 7": 5, "saturday": 5,
    "chu nhat": 6, "sunday": 6,
}

_WEEKDAY_PATTERN = (
    r"\b(?:(next|this)\s+)?(monday|tuesday|wednesday|thursday|friday|saturday|sunday"
    r"|thu\s+(?:hai|ba|tu|nam|sau|bay|[2-7])|chu\s+nhat)"
    r"(?:\s+(tuan\s+sau|tuan\s+toi|tuan\s+nay))?\b"
)


def parse_date_expression(
    message: str,
    *,
    today: date | None = None,
    timezone_name: str | None = None,
) -> dict[str, Any] | None:
    """Parse a natural-language Vietnamese or English date expression.

    Returns ``{"date": ISO_DATE, "year_specified": bool, "month": int | None, "day": int | None}``
    or ``None`` when no date expression is present.
    """
    text = unaccent(message)
    ref_today = today or local_today(timezone_name)

    if re.search(r"\b(?:tomorrow|ngay mai|sang mai|trua mai|chieu mai|toi mai)\b", text):
        resolved = ref_today + timedelta(days=1)
        return {"date": resolved.isoformat(), "year_specified": True, "month": resolved.month, "day": resolved.day}
    if re.search(r"\b(?:ngay mot|ngay kia)\b", text):
        resolved = ref_today + timedelta(days=2)
        return {"date": resolved.isoformat(), "year_specified": True, "month": resolved.month, "day": resolved.day}
    if re.search(r"\b(?:today|hom nay|sang nay|trua nay|chieu nay|toi nay)\b", text):
        return {"date": ref_today.isoformat(), "year_specified": True, "month": ref_today.month, "day": ref_today.day}
    if re.search(r"\b(?:cuoi tuan nay|this weekend)\b", text):
        resolved = ref_today + timedelta(days=(5 - ref_today.weekday()) % 7)
        return {"date": resolved.isoformat(), "year_specified": True, "month": resolved.month, "day": resolved.day}
    if re.search(r"\b(?:cuoi tuan sau|cuoi tuan toi|next weekend)\b", text):
        current_week_monday = ref_today - timedelta(days=ref_today.weekday())
        resolved = current_week_monday + timedelta(days=12)
        return {"date": resolved.isoformat(), "year_specified": True, "month": resolved.month, "day": resolved.day}
    if re.search(r"\b(?:yesterday|hom qua)\b", text):
        resolved = ref_today - timedelta(days=1)
        return {"date": resolved.isoformat(), "year_specified": True, "month": resolved.month, "day": resolved.day}

    iso_dates = list(re.finditer(r"\b\d{4}-\d{2}-\d{2}\b", text))
    iso_date = (iso_dates[-1] if re.search(r"\bfrom\b.+\bto\b", text) else iso_dates[0]) if iso_dates else None
    if iso_date:
        try:
            chosen = date.fromisoformat(iso_date.group())
            return {"date": chosen.isoformat(), "year_specified": True, "month": chosen.month, "day": chosen.day}
        except ValueError:
            pass

    if vn_long := re.search(r"\b(?:ngay\s+)?(\d{1,2})\s+thang\s+(\d{1,2})(?:\s+nam\s+(\d{4}))?\b", text):
        try:
            day_num = int(vn_long.group(1))
            month_num = int(vn_long.group(2))
            year_specified = vn_long.group(3) is not None
            year = int(vn_long.group(3)) if year_specified else ref_today.year
            chosen = date(year, month_num, day_num)
            if not year_specified and chosen < ref_today:
                chosen = date(year + 1, month_num, day_num)
            return {"date": chosen.isoformat(), "year_specified": year_specified, "month": month_num, "day": day_num}
        except ValueError:
            pass

    if numeric_date := re.search(r"\b(\d{1,2})[/\-](\d{1,2})(?:[/\-](\d{4}))?\b", text):
        try:
            day_num = int(numeric_date.group(1))
            month_num = int(numeric_date.group(2))
            year_specified = numeric_date.group(3) is not None
            year = int(numeric_date.group(3)) if year_specified else ref_today.year
            chosen = date(year, month_num, day_num)
            if not year_specified and chosen < ref_today:
                chosen = date(year + 1, month_num, day_num)
            return {"date": chosen.isoformat(), "year_specified": year_specified, "month": month_num, "day": day_num}
        except ValueError:
            pass

    if weekday_match := re.search(_WEEKDAY_PATTERN, text):
        en_rel = weekday_match.group(1)
        day_name = re.sub(r"\s+", " ", weekday_match.group(2))
        vn_rel = re.sub(r"\s+", " ", weekday_match.group(3)) if weekday_match.group(3) else None
        target_wd = _WEEKDAY_MAP.get(day_name)
        if target_wd is not None:
            current_week_monday = ref_today - timedelta(days=ref_today.weekday())
            if en_rel == "next" or vn_rel in {"tuan sau", "tuan toi"}:
                chosen = current_week_monday + timedelta(days=7 + target_wd)
            elif en_rel == "this" or vn_rel == "tuan nay":
                chosen = current_week_monday + timedelta(days=target_wd)
            else:
                chosen = ref_today + timedelta(days=(target_wd - ref_today.weekday()) % 7)
            return {"date": chosen.isoformat(), "year_specified": True, "month": chosen.month, "day": chosen.day}

    return None


_AMBIGUOUS_BARE_TIME_RE = re.compile(
    r"\b(?:luc\s*)?([1-7])(?:(?::|\s*gio\s*|\s*h\s*)(\d{2})|\s*(?:(?:gio|h)\s*)?ruoi|\s*(?:gio|h))\b(?!\s*(?:sang|trua|chieu|toi|dem|am|pm)\b)",
)


def ambiguous_time_expression(message: str) -> str | None:
    """Return an ambiguous bare 1-7 hour expression lacking AM/PM or period, if any."""
    text = unaccent(message)
    if re.search(r"\b(?:sang|trua|chieu|toi|dem|am|pm)\b", text):
        return None
    # Ignore durations like "2h" when not preceded by luc/at? Wait: "1 giờ" is time;
    # "tieng" is duration, "h"/"gio" with 1..7 without period is ambiguous time.
    match = _AMBIGUOUS_BARE_TIME_RE.search(text)
    if not match:
        return None
    # Exclude if followed by "tieng" or "phut" or "nguoi"
    after = text[match.end():].lstrip()
    if re.match(r"^(?:phut|p\b|tieng|nguoi|khach|suat)\b", after):
        return None
    return match.group(0).strip()


def extract_therapist_gender(message: str) -> str | None:
    """Extract requested therapist gender ('Female' or 'Male') without guessing from names."""
    text = unaccent(message).strip(" .!?,")
    if re.search(
        r"\b(?:nhan vien|ky thuat vien|ktv|tho|ban)\s+nu\b"
        r"|\bnu\s+(?:nao|ranh|gioi)\b"
        r"|\b(?:female|woman|women)\b"
        r"|^nu$",
        text,
    ):
        return "Female"
    if re.search(
        r"\b(?:nhan vien|ky thuat vien|ktv|tho|ban)\s+nam\b"
        r"|\bnam\s+(?:gioi|nao|ranh)\b"
        r"|\bmale\b"
        r"|^nam$",
        text,
    ):
        return "Male"
    return None


def _clock(hour_text: str, minute_text: str | None, meridiem: str | None) -> str | None:
    hour = int(hour_text)
    minute = int(minute_text or 0)
    if minute > 59 or (meridiem and not 1 <= hour <= 12) or hour > 23:
        return None
    if meridiem == "pm" and hour < 12:
        hour += 12
    if meridiem == "am" and hour == 12:
        hour = 0
    return time(hour, minute).strftime("%H:%M")


def ambiguous_booking_fields(message: str) -> set[str]:
    """Find incompatible explicit values without choosing one by accident."""
    text = unaccent(message)
    if re.search(r"\bfrom\b.+\bto\b|\bnot\b.+\bbut\b|\btu\b.+\b(?:sang|thanh)\b|(?:doi|chuyen|sua)\b.*\b(?:sang|thanh)\b", text):
        return set()
    ambiguous = set()
    dates = set(re.findall(r"\b\d{4}-\d{2}-\d{2}\b|\b(?:today|tomorrow|hom nay|ngay mai)\b", text))
    if len(dates) > 1:
        ambiguous.add("date")
    clocks = set(re.findall(
        r"\b\d{1,2}(?::\d{2}|\s*(?:gio|h)\s*\d{2})\b|\b\d{1,2}(?::\d{2})?\s*(?:am|pm|gio|h)\b", text
    ))
    if len(clocks) > 1:
        ambiguous.add("time")
    durations = set(re.findall(r"\b\d+[\s-]*(?:minutes?|mins?|phut|hours?|hrs?)\b", text))
    if len(durations) > 1:
        ambiguous.add("duration")
    return ambiguous


def extract_booking_details(message: str) -> dict[str, str | int]:
    """Extract only values that appear in the customer's current message."""
    text = unaccent(message)
    details: dict[str, str | int] = {}
    today = local_today()

    phone = re.search(r"(?<!\d)(?:\+?84|0)\d{8,10}(?!\d)|(?<!\d)\d{9,11}(?!\d)", text)
    if phone:
        details["phone_number"] = phone.group()
    # Mask long phone numbers and 6-digit OTP codes before numeric entity matching.
    safe_text = re.sub(r"(?<!\d)(?:\+?\d{6,12})(?!\d)", " ", text)

    parsed_date = parse_date_expression(message, today=today)
    if parsed_date:
        details["date"] = parsed_date["date"]

    people = next(
        (
            m for m in re.finditer(
                r"(?<!:)\b(\d+)\s*(?:people|persons?|ppl|guests?|spots?|nguoi|khach|suat|cho|ve)\b",
                safe_text,
            )
            if int(m.group(1)) > 0
        ),
        None,
    )
    if people:
        details["number_of_people"] = int(people.group(1))
    elif re.search(
        r"\b(?:both of us|two of us|two spots?|hai nguoi|hai khach|hai suat|hai cho|hai ve|hai vo chong|vo chong|di cung ban|for a couple\b(?!\s+(?:massage|service|treatment))|for the two of us)\b",
        safe_text,
    ):
        details["number_of_people"] = 2
    elif re.search(r"\b(?:just me|only me|myself|mot nguoi|mot khach|mot suat|mot minh|1 minh)\b", safe_text):
        details["number_of_people"] = 1
    elif re.search(r"\b(?:ba nguoi|ba khach|ba suat)\b", safe_text):
        details["number_of_people"] = 3
    elif re.search(r"\b(?:bon nguoi|bon khach|ca gia dinh)\b", safe_text):
        details["number_of_people"] = 4
    else:
        of_us = re.search(r"\b(one|two|three|four)\s+of us\b", safe_text)
        word_people = re.search(
            r"\b(?:for|make it|to)\s+(one|two|three|four)\s*(?:people|persons?|guests?)?\b",
            safe_text,
        )
        num_guests = re.search(r"\b(?:number of guests|guests?)\b.*\bto\s+(\d+)\b", safe_text)
        if of_us or word_people:
            details["number_of_people"] = {
                "one": 1, "two": 2, "three": 3, "four": 4,
            }[(of_us or word_people).group(1)]
        elif num_guests and int(num_guests.group(1)) > 0:
            details["number_of_people"] = int(num_guests.group(1))

    duration = re.search(r"\b(\d+)[\s-]*(min(?:ute)?s?|m|hours?|hrs?|phut|p|tieng)\b", safe_text)
    if duration and int(duration.group(1)) > 0:
        amount = int(duration.group(1))
        unit = duration.group(2)
        if unit == "p" and not (10 <= amount <= 240):
            pass
        else:
            details["duration"] = amount * 60 if unit.startswith(("hour", "hr", "tieng")) else amount
    elif re.search(r"\b(?:mot|1)\s*tieng\s*ruoi\b|\b1\.5\s*(?:tieng|hours?|hrs?)\b", safe_text):
        details["duration"] = 90
    elif re.search(r"\bnua\s*tieng\b", safe_text):
        details["duration"] = 30
    elif re.search(r"\bmot\s*tieng\b", safe_text):
        details["duration"] = 60
    elif re.search(r"\bhai\s*tieng\b", safe_text):
        details["duration"] = 120

    phone = re.search(r"(?<!\d)\d{10,11}(?!\d)", normalize_phone_numbers(text))
    if phone:
        details["phone_number"] = phone.group()

    corrected = bool(re.search(
        r"\bfrom\b.+\bto\b|\bnot\b.+\bbut\b|\btu\b.+\b(?:sang|thanh)\b|(?:doi|chuyen|sua)\b.*\b(?:sang|thanh)\b",
        safe_text,
    ))
    clock_matches = list(re.finditer(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", safe_text))
    clock_match = (clock_matches[-1] if corrected else clock_matches[0]) if clock_matches else None
    if clock_match is None:
        clock_matches = list(re.finditer(r"\b(\d{1,2}):(\d{2})\b", safe_text))
        clock_match = (clock_matches[-1] if corrected else clock_matches[0]) if clock_matches else None
    if clock_match is None:
        clock_matches = list(re.finditer(
            r"\b(?:luc\s*)?(\d{1,2})(?:(?::|\s*gio\s*|\s*h\s*)(\d{2})(?!\s*(?:phut|p\b|minutes?|mins?))|\s*(?:(?:gio|h)\s*)?ruoi|\s*(?:gio|h))\b",
            safe_text,
        ))
        clock_match = (clock_matches[-1] if corrected else clock_matches[0]) if clock_matches else None
    if clock_match is None:
        clock_match = re.search(
            r"\b(?:at|around|about|after|before|luc|khoang|tam)\s+(\d{1,2})(?::(\d{2}))?\b(?!\s*(?::|am\b|pm\b|minutes?\b|phut\b|p\b|nguoi\b|khach\b|suat\b|cho\b|ve\b))",
            safe_text,
        )
    if clock_match:
        raw_match = clock_match.group(0)
        meridiem = clock_match.group(3) if clock_match.lastindex == 3 else None
        minute_part = "30" if "ruoi" in raw_match else clock_match.group(2)
        hour_num = int(clock_match.group(1))
        # Do not silently convert bare 1-7 without meridiem/period (e.g. "1 giờ") to 01:00.
        is_ambiguous_bare = (
            meridiem is None
            and 1 <= hour_num <= 7
            and not re.search(r"\b(?:sang|trua|chieu|toi|dem)\b", safe_text[clock_match.end():clock_match.end() + 15])
        )
        clock = None if is_ambiguous_bare else _clock(clock_match.group(1), minute_part, meridiem)
        if clock:
            prefix = safe_text[max(0, clock_match.start() - 12):clock_match.start()]
            modifier = re.search(
                r"\b(around|about|after|before|khoang|tam)\s*$", prefix
            ) or re.match(r"(around|about|after|before|khoang|tam)\b", raw_match)
            if modifier:
                mod_key = "around" if modifier.group(1) in {"khoang", "tam"} else modifier.group(1)
                details["time_preference"] = f"{mod_key}:{clock}"
            else:
                details["start_time"] = clock
    vn_matches = list(re.finditer(
        r"\b(?:luc\s*)?(\d{1,2})(?:(?::|\s*gio\s*|\s*h\s*)(\d{2})|\s*(?:(?:gio|h)\s*)?ruoi|\s*(?:gio|h))?\s*(sang|trua|chieu|toi|dem)\b",
        safe_text,
    ))
    vietnamese_clock = (vn_matches[-1] if corrected else vn_matches[0]) if vn_matches else None
    if vietnamese_clock:
        raw_vn = vietnamese_clock.group(0)
        hour = int(vietnamese_clock.group(1))
        minute = 30 if "ruoi" in raw_vn else int(vietnamese_clock.group(2) or 0)
        period = vietnamese_clock.group(3)
        if hour <= 23 and minute <= 59:
            if period in {"chieu", "toi", "dem"} and 1 <= hour < 12:
                hour += 12
            elif period == "trua" and 1 <= hour <= 4:
                hour += 12
            elif period in {"sang", "dem"} and hour == 12:
                hour = 0
            details["start_time"] = time(hour, minute).strftime("%H:%M")
    if "start_time" not in details and re.search(r"\b(?:noon|midday|buoi trua|trua)\b", safe_text):
        details["start_time"] = "12:00"
    if "start_time" not in details and "time_preference" not in details:
        for label in ("morning", "afternoon", "evening", "tonight"):
            if re.search(rf"\b{label}\b", safe_text):
                details["time_preference"] = label
                break
    correction = re.search(
        r"\b(?:from\b.+\bto|not\b.+\bbut|tu\b.+\b(?:sang|thanh)|(?:doi|chuyen|sua)\b.*\b(?:sang|thanh))\s+(.+)$",
        text,
    )
    if correction:
        target = extract_booking_details(correction.group(1))
        details.update(target)
    return details


def contextual_number(message: str, field: str) -> tuple[str | int | None, bool]:
    """Interpret a bare number only as the detail currently being requested."""
    stripped = message.strip()
    if not re.fullmatch(r"\d{1,3}", stripped):
        return None, False
    value = int(stripped)
    if field == "time":
        return (f"{value:02d}:00" if value <= 23 else None), True
    if field in {"duration", "number_of_people"}:
        return (value if value > 0 else None), True
    return None, False


def matches_preference(value: str, preference: str) -> bool:
    """Rank only slots already returned as available by Flask."""
    minutes = time.fromisoformat(value).hour * 60 + time.fromisoformat(value).minute
    windows = {
        "morning": (8 * 60, 12 * 60),
        "afternoon": (12 * 60, 17 * 60),
        "evening": (17 * 60, 22 * 60),
        "tonight": (18 * 60, 22 * 60),
    }
    if preference in windows:
        start, end = windows[preference]
        return start <= minutes < end
    modifier, _, anchor = preference.partition(":")
    try:
        anchor_time = time.fromisoformat(anchor)
    except ValueError:
        return False
    anchor_minutes = anchor_time.hour * 60 + anchor_time.minute
    if modifier in {"around", "about"}:
        return abs(minutes - anchor_minutes) <= 60
    if modifier == "after":
        return minutes >= anchor_minutes
    if modifier == "before":
        return minutes <= anchor_minutes
    return False


def preference_rank(value: str, preference: str) -> tuple[int, str]:
    """Order Flask-returned slots by closeness to the stated preference."""
    slot = time.fromisoformat(value)
    minutes = slot.hour * 60 + slot.minute
    named_targets = {
        "morning": 10 * 60, "afternoon": 14 * 60 + 30,
        "evening": 18 * 60, "tonight": 19 * 60,
    }
    if preference in named_targets:
        return abs(minutes - named_targets[preference]), value
    modifier, _, anchor = preference.partition(":")
    try:
        anchor_time = time.fromisoformat(anchor)
        target = anchor_time.hour * 60 + anchor_time.minute
    except ValueError:
        return minutes, value
    return abs(minutes - target), value


def validated_llm_details(message: str, candidate: dict) -> dict[str, str | int]:
    """Keep only well-formed candidate values supported by words in this turn."""
    text = message.casefold()
    accepted: dict[str, str | int] = {}
    candidate_date = candidate.get("date")
    if isinstance(candidate_date, str):
        try:
            normalized = date.fromisoformat(candidate_date).isoformat()
            today = local_today()
            if (
                normalized in text
                or (re.search(r"\btoday\b", text) and normalized == today.isoformat())
                or (re.search(r"\btomorrow\b", text) and normalized == (today + timedelta(days=1)).isoformat())
            ):
                accepted["date"] = normalized
        except ValueError:
            pass
    stated = extract_booking_details(message)
    candidate_time = candidate.get("start_time")
    if isinstance(candidate_time, str):
        try:
            parsed = time.fromisoformat(candidate_time)
            hour_word = {
                1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six",
                7: "seven", 8: "eight", 9: "nine", 10: "ten", 11: "eleven", 12: "twelve",
            }[parsed.hour % 12 or 12]
            period = (
                r"\b(?:afternoon|evening|night)\b" if parsed.hour >= 12
                else r"\bmorning\b"
            )
            numeric = re.search(
                r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b|\b(\d{1,2}):(\d{2})\b",
                text,
            )
            numeric_time = None
            if numeric:
                if numeric.group(1):
                    numeric_time = _clock(numeric.group(1), numeric.group(2), numeric.group(3))
                else:
                    numeric_time = _clock(numeric.group(4), numeric.group(5), None)
            spelled = (
                parsed.minute == 0
                and re.search(rf"\b{hour_word}\b", text)
                and re.search(period, text)
            )
            target_time = parsed.strftime("%H:%M")
            if numeric_time == target_time or spelled or stated.get("start_time") == target_time:
                accepted["start_time"] = target_time
        except ValueError:
            pass
    candidate_preference = candidate.get("time_preference")
    if isinstance(candidate_preference, str):
        label = candidate_preference.split(":", 1)[0]
        if label in {"morning", "afternoon", "evening", "tonight", "around", "after", "before"}:
            plain_text = unaccent(message)
            if re.search(rf"\b{label}\b", text) or (
                label == "around" and re.search(r"\b(?:khoang|tam)\b", plain_text)
            ):
                if candidate_preference in {"morning", "afternoon", "evening", "tonight"}:
                    accepted["time_preference"] = candidate_preference
                elif ":" in candidate_preference:
                    try:
                        anchor = time.fromisoformat(candidate_preference.split(":", 1)[1])
                        if re.search(
                            r"\b\d{1,2}(?::\d{2})?\s*(?:am|pm|gio|h)\b|\b\d{1,2}:\d{2}\b|\b\d{1,2}\s*(?:gio|h)\s*\d{2}\b",
                            plain_text,
                        ):
                            accepted["time_preference"] = f"{label}:{anchor.strftime('%H:%M')}"
                    except ValueError:
                        pass
    for field in ("duration", "number_of_people"):
        value = candidate.get(field)
        if type(value) is int and value == stated.get(field):
            accepted[field] = value
    phone = candidate.get("phone_number")
    if isinstance(phone, str) and re.fullmatch(r"\d{9,11}", phone) and phone in message:
        accepted["phone_number"] = phone
    return accepted
