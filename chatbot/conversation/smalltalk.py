"""Rich, honest replies for questions the booking flow does not cover.

Nothing here invents a spa policy: when the business has not published a rule, the
reply says so and offers what the assistant *can* do (move the booking, check slots, ...).
"""

import re
import unicodedata

from chatbot.conversation.language import unaccent

_CLOCK = re.compile(r"(?<![\d:])(\d{1,2})\s*(?:(?::|h|g|gio)\s*(\d{2})?|(?::(\d{2}))?\s*(am|pm)\b)(?!\d)")
_ARRIVE = r"(?:den|toi|ghe|qua|vao|co mat|arrive|arriving|come|coming|get there|be there|show up|reach)"
_QUESTION = (r"(?:nhu the nao|the nao|thi sao|sao|duoc khong|co sao khong|co duoc khong|"
             r"co bi gi khong|bi sao khong|ra sao|\?|what happens|what if|is that ok|will|can i|do i)")
_LATE_ACCENTED = re.compile(r"(?:muộn|trễ|trể)")
_LATE_PLAIN = re.compile(
    r"\b(?:den|di|ve|toi)\s+tre\b|\b(?:den|di|ve)\s+muon\b(?!\s+(?:dat|hoi|xem|biet|doi|huy))"
    r"|\blate arrival\b|\b(?:arrive|arriving|am|is|be|was|running|come|coming|get there|show up)\s+"
    r"(?:a bit |a little |slightly |\d+ minutes? )?late\b|\bi'?m late\b|\bif i(?:'m| am)? late\b|\bhaving to be late\b")


def _fmt(minutes: int) -> str:
    return f"{(minutes // 60) % 24}:{minutes % 60:02d}"


def _clock_times(plain: str) -> list[int]:
    times = []
    for match in _CLOCK.finditer(plain):
        hour = int(match.group(1))
        minute = int(match.group(2) or match.group(3) or 0)
        meridiem = match.group(4)
        if meridiem == "pm" and hour < 12:
            hour += 12
        elif meridiem == "am" and hour == 12:
            hour = 0
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            times.append(hour * 60 + minute)
    return times


def is_late_question(message: str) -> bool:
    """A customer asking what happens if they arrive after the booked time."""
    raw = unicodedata.normalize("NFC", message.casefold())
    plain = unaccent(message)
    if re.search(r"\b(?:huy|cancel)", plain):
        return False  # late *cancellation* is a different, documented policy
    if _LATE_ACCENTED.search(raw) or _LATE_PLAIN.search(plain):
        return True
    times = _clock_times(plain)
    return (len(times) >= 2 and times[0] != times[1]
            and bool(re.search(rf"\b{_ARRIVE}\b", plain)) and bool(re.search(_QUESTION, plain)))


def late_arrival_reply(message: str, vi: bool) -> str:
    """Late-arrival policy: <10 min full service, 10-15 may shorten, 15-30 shop adjusts, >30 reschedule/cancel."""
    plain = unaccent(message)
    times = _clock_times(plain)
    delay = None
    booked = arrival = None
    if len(times) >= 2 and times[0] != times[1]:
        booked, arrival = times[0], times[1]
        if arrival > booked:
            delay = arrival - booked
    stated = re.search(r"\b(?:tre|muon|late)\s*(?:khoang\s*)?(\d{1,3})\s*(phut|p\b|tieng|minutes?|hours?)", plain) \
        or re.search(r"\b(\d{1,3})\s*(phut|tieng|minutes?|hours?)\s*(?:nua|tre|muon|late)", plain)
    if stated and delay is None:
        delay = int(stated.group(1)) * (60 if stated.group(2) in {"tieng", "hour", "hours"} else 1)
    duration = None
    dur = re.search(r"(?:lieu trinh|massage|dich vu|duration|session|service)\D{0,12}(\d{2,3})\s*(?:phut|min)", plain) \
        or re.search(r"(\d{2,3})\s*(?:phut|min)\s*(?:massage|lieu trinh|dich vu|session)", plain)
    if dur:
        duration = int(dur.group(1))
        if duration == delay:
            duration = None
    policy_vi = (
        "Chính sách đến trễ khi BÁO TRƯỚC (như bạn đang làm):\n"
        "• Trễ dưới 15 phút: giữ lịch, cố gắng phục vụ đủ thời lượng nếu có thể.\n"
        "• Trễ 15–30 phút: tiệm kiểm tra lịch trống, có thể rút ngắn liệu trình hoặc đổi khung giờ.\n"
        "• Trễ 30–60 phút: ưu tiên chuyển sang khung giờ khác nếu không đủ thời gian phục vụ.\n"
        "• Nếu tiệm không thể tiếp nhận, bạn được hỗ trợ đổi lịch và không bị tính là no-show; tiền cọc được bảo lưu khi đổi lịch.\n"
        "• Mọi thay đổi về thời lượng hoặc dịch vụ cần bạn xác nhận trước khi bắt đầu.\n"
        "Nếu KHÔNG báo trước: trễ dưới 10 phút vẫn phục vụ đủ nếu lịch cho phép; 10–15 phút có thể rút ngắn; 15–30 phút tiệm "
        "có thể điều chỉnh liệu trình/nhân viên/phòng; trên 30 phút có thể bị tính là no-show. Thời gian trễ không được bù, "
        "nên đến sớm 10–15 phút. Báo càng sớm càng được hỗ trợ tốt."
    )
    policy_en = (
        "Late-arrival policy when you GIVE NOTICE (as you are doing now):\n"
        "• Under 15 minutes late: we keep the booking and try to give the full session.\n"
        "• 15–30 minutes late: we check availability; the session may be shortened or moved to another slot.\n"
        "• 30–60 minutes late: we prefer moving you to another slot if there isn't enough time.\n"
        "• If the shop can't take you, we help you reschedule and it is not a no-show; the deposit is kept when you reschedule.\n"
        "• Any change to duration or service needs your confirmation before it starts.\n"
        "Without notice: under 10 minutes → full service if the schedule allows; 10–15 → may be shortened; 15–30 → the shop "
        "may adjust treatment/therapist/room; over 30 → may count as a no-show. Lost time is not compensated, so arrive "
        "10–15 minutes early. The earlier you tell us, the better we can help."
    )
    if delay is None:
        return (policy_vi + "\n\nBạn dự kiến đến trễ bao nhiêu phút (một con số cụ thể) và liệu trình dài bao nhiêu phút? "
                "Mình sẽ tính luôn thời gian còn lại cho bạn.") if vi else (
            policy_en + "\n\nHow many minutes late do you expect (one concrete number) and how long is your session? "
            "I'll work out the time left right away.")
    if delay < 15:
        tier_vi, tier_en = "dưới 15 phút → giữ lịch, cố gắng phục vụ đủ thời lượng", "under 15 minutes → we keep the booking and aim for the full session"
    elif delay <= 30:
        tier_vi, tier_en = ("15–30 phút → tiệm kiểm tra lịch trống, có thể rút ngắn liệu trình hoặc đổi khung giờ",
                            "15–30 minutes → we check availability; the session may be shortened or moved")
    elif delay <= 60:
        tier_vi, tier_en = ("30–60 phút → ưu tiên chuyển sang khung giờ khác nếu không đủ thời gian phục vụ",
                            "30–60 minutes → we prefer moving you to another slot if time is short")
    else:
        tier_vi, tier_en = ("trên 60 phút → nên đổi lịch; tiệm hỗ trợ đổi và không tính no-show nếu bạn đã báo trước",
                            "over 60 minutes → please reschedule; we help and it isn't a no-show if you told us in advance")
    remain_vi = remain_en = ""
    if duration:
        left = max(duration - delay, 0)
        if delay < 15:
            remain_vi, remain_en = (f"\nLiệu trình {duration} phút, bạn trễ {delay} phút: thường vẫn đủ {duration} phút nếu lịch cho phép "
                                    f"(nếu phải kết thúc đúng giờ cũ thì còn {left} phút).",
                                    f"\nSession {duration} min, {delay} min late: normally still the full {duration} min if the schedule allows "
                                    f"(if it must end at the original time, {left} min remain).")
        elif delay <= 60:
            remain_vi, remain_en = (f"\nNếu kết thúc đúng giờ cũ: {duration} − {delay} = {left} phút còn lại (thời gian trễ không được bù).",
                                    f"\nIf it ends at the original time: {duration} − {delay} = {left} min left (lost time is not compensated).")
        else:
            remain_vi, remain_en = (f"\nNếu vẫn làm kịp: {duration} − {delay} = {left} phút, nhưng nên đổi lịch.",
                                    f"\nIf still done: {duration} − {delay} = {left} min, but rescheduling is better.")
    if vi:
        opening = (f"Bạn đặt lúc {_fmt(booked)}, dự kiến tới lúc {_fmt(arrival)} (trễ {delay} phút): " if booked is not None
                   else f"Bạn trễ khoảng {delay} phút: ")
        ask = ("\nCho mình biết liệu trình dài bao nhiêu phút (ví dụ 60) để mình tính thời gian còn lại." if not duration else "")
        return (opening + tier_vi + "." + remain_vi + ask + "\n\n" + policy_vi
                + "\nMình có thể kiểm tra giờ trống gần nhất để bạn đổi lịch nếu cần (đổi lịch cần OTP).")
    opening = (f"You booked {_fmt(booked)} and expect to arrive at {_fmt(arrival)} ({delay} min late): " if booked is not None
               else f"You are about {delay} minutes late: ")
    ask = ("\nTell me the session length in minutes (e.g. 60) and I'll work out the time left." if not duration else "")
    return (opening + tier_en + "." + remain_en + ask + "\n\n" + policy_en
            + "\nI can check the nearest free slot if you'd like to reschedule (changing a booking needs an OTP).")


_ABOUT_ASSISTANT = (
    (r"\b(?:ban la ai|ban la gi|ban ten gi|ten ban la gi|who are you|what are you|your name)\b", "identity"),
    (r"\b(?:ban la (?:nguoi that|nguoi hay|robot|bot|ai)|are you (?:a )?(?:human|real|robot|bot)|nguoi that khong)\b", "bot"),
    (r"\b(?:ban lam duoc gi|ban giup (?:duoc )?gi|ban co the lam gi|what can you do|how can you help|giup gi duoc)\b", "abilities"),
    (r"\b(?:cam on|thanks|thank you|thank u|cam ơn|camon)\b", "thanks"),
    (r"\b(?:khoe khong|the nao roi|how are you|how's it going|dang lam gi)\b", "how"),
    (r"\b(?:ban bao nhieu tuoi|ban bao nhieu tuoi|how old are you|ban o dau|ban co nguoi yeu|ban co ban trai|ban co ban gai|"
     r"ban thich gi|ban an com chua|ban an chua)\b", "personal"),
    (r"\b(?:gioi qua|tuyet voi|hay qua|great|awesome|good job|well done)\b", "praise"),
    (r"\b(?:te qua|do qua|ngu qua|khong hieu|chan qua|useless|stupid)\b", "complaint"),
)

_REPLIES_VI = {
    "identity": "Mình là trợ lý đặt lịch AI của hệ thống massage. Mình giúp xem chi nhánh, dịch vụ và giá, nhân viên, khung giờ trống, "
                "đặt/đổi/hủy lịch và giải đáp chính sách. Mình chỉ dùng thông tin có trong hệ thống nên không bịa điều chưa được công bố.",
    "bot": "Mình là chatbot AI, không phải người thật. Mình tra cứu dữ liệu thật của hệ thống để trả lời, và mọi thao tác đặt/sửa/hủy "
           "đều cần bạn xác nhận trước khi thực hiện.",
    "abilities": "Mình có thể: xem chi nhánh và giờ mở cửa, xem dịch vụ và giá, gợi ý dịch vụ theo nhu cầu, cho biết nhân viên nào làm dịch vụ bạn "
                 "quan tâm, kiểm tra khung giờ trống, đặt/đổi/hủy lịch, và giải đáp chính sách (hủy muộn, thanh toán, thành viên, gói). "
                 "Bạn thử hỏi: “Ai làm massage chân?” hoặc “Mai 7 giờ tối còn chỗ không?”",
    "thanks": "Không có gì ạ! Cần đặt lịch hay hỏi thêm gì cứ nhắn mình nhé.",
    "how": "Mình ổn, cảm ơn bạn đã hỏi! Hôm nay bạn muốn xem dịch vụ, tìm giờ trống hay đặt lịch massage?",
    "personal": "Mình là trợ lý AI nên không có tuổi hay đời sống riêng, nhưng mình rất sẵn lòng lo chuyện đặt lịch cho bạn. "
                "Bạn muốn xem dịch vụ hay tìm giờ trống không?",
    "praise": "Cảm ơn bạn! Mình rất vui được giúp. Bạn còn muốn xem dịch vụ hay đặt lịch gì nữa không?",
    "complaint": "Xin lỗi nếu mình trả lời chưa đúng ý. Bạn nói rõ hơn giúp mình nhé: bạn muốn hỏi về dịch vụ, giá, nhân viên, giờ trống "
                 "hay đặt/đổi/hủy lịch? Nếu cần, bạn cũng có thể liên hệ trực tiếp chi nhánh.",
}
_REPLIES_EN = {
    "identity": "I'm the AI booking assistant for this massage business. I can show branches, services and prices, therapists, free slots, "
                "and book/change/cancel appointments, and explain policies. I only use information from the system, so I won't make up rules.",
    "bot": "I'm an AI chatbot, not a person. I look up the system's real data to answer, and nothing is booked, changed or cancelled "
           "until you confirm.",
    "abilities": "I can show branches and opening hours, services and prices, suggest a service for what you need, tell you which therapists do a "
                 "service, check free slots, book/change/cancel, and explain policies (late cancellation, payment, membership, packages). "
                 "Try: “Who does foot massage?” or “Is 7pm tomorrow free?”",
    "thanks": "You're welcome! Message me any time you want to book or ask something.",
    "how": "Doing well, thanks for asking! Would you like to see services, find a free time, or book a massage?",
    "personal": "I'm an AI assistant, so no age or personal life to share, but I'm happy to sort out your booking. "
                "Want to see services or find a free time?",
    "praise": "Thank you! Happy to help. Anything else you'd like to see or book?",
    "complaint": "Sorry if that wasn't what you meant. Tell me a bit more: is it about services, prices, therapists, free times "
                 "or booking/changing/cancelling? You can also contact the branch directly.",
}


def small_talk_reply(message: str, vi: bool) -> str | None:
    plain = unaccent(message).strip()
    if len(plain.split()) > 14:
        return None
    for pattern, key in _ABOUT_ASSISTANT:
        if re.search(pattern, plain):
            return (_REPLIES_VI if vi else _REPLIES_EN)[key]
    return None


def no_answer_reply(vi: bool) -> str:
    """When neither the knowledge base nor live data answers: say so, then show what does work."""
    if vi:
        return ("Câu này mình chưa có thông tin xác thực để trả lời chắc chắn, và mình không muốn đoán sai. "
                "Bạn có thể hỏi trực tiếp chi nhánh, hoặc thử hỏi mình về:\n"
                "• Dịch vụ và giá: “Massage chân giá bao nhiêu?”\n"
                "• Nhân viên: “Ai làm massage chân?”, “Có nhân viên nữ không?”\n"
                "• Giờ trống: “Mai 7 giờ tối còn chỗ không?”\n"
                "• Chính sách: hủy muộn, thanh toán, hạng thành viên, gói định kỳ\n"
                "• Đặt, đổi hoặc hủy lịch")
    return ("I couldn't find a reliable answer in our knowledge base, and I'd rather not guess. "
            "You can ask the branch directly, or try asking me about:\n"
            "• Services and prices: “How much is foot massage?”\n"
            "• Therapists: “Who does foot massage?”, “Any female therapists?”\n"
            "• Free times: “Is 7pm tomorrow available?”\n"
            "• Policies: late cancellation, payment, membership, packages\n"
            "• Booking, changing or cancelling")
