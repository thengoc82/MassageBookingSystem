"""Customer language handling. Business values and tool arguments stay canonical."""

import re
import unicodedata


def unaccent(text: str) -> str:
    normalized = unicodedata.normalize("NFD", text.casefold().replace("đ", "d"))
    return "".join(char for char in normalized if unicodedata.category(char) != "Mn")


def detect_language(message: str) -> str | None:
    """Return a language only when the customer's words give useful evidence."""
    plain = unaccent(message)
    if plain.strip(" .!?,") in {"co", "vang", "dong y", "xac nhan", "nu", "bat ky", "khong quan trong"}:
        return "vi"
    vi = len(re.findall(
        r"\b(?:toi|minh|muon|dat lich|ngay mai|hom nay|chi nhanh|nhan vien|ky thuat vien|"
        r"con cho|ranh|khong|nguoi|gio|phut|huy lich|doi lich|xin chao|cam on|"
        r"giup|tam biet|tra cuu|dich vu|gia|doi|chuyen|sang mai|chieu mai|phong rieng|"
        r"co the|bao nhieu|nhung|co so|cua hang|dia diem|nao|goi y|de xuat|thu gian|moi|tinh dau|da nong|so sanh|"
        r"mo cua|dong cua|dia chi|o dau|may gio|con chi nhanh|thong tin|"
        r"lich hen|xem lich|kiem tra|tuan sau|tuan nay|thang)\b", plain
    ))
    en = len(re.findall(
        r"\b(?:want|book|booking|appointment|tomorrow|today|therapist|available|"
        r"branch|people|change|cancel|hello|thanks|what|where|when|which|how|address|"
        r"hours|open|close|services?|prices?|recommend|suggest|details|store)\b", plain
    ))
    if vi > en and vi:
        return "vi"
    if en > vi and en:
        return "en"
    if vi == 0 and en == 0 and re.search(
        r"[ăâđêôơưĂÂĐÊÔƠƯáàảãạấầẩẫậắằẳẵặéèẻẽẹếềểễệíìỉĩịóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵ]",
        message,
    ):
        return "vi"
    return None


def canonicalize_vietnamese(message: str) -> str:
    """Normalize common Vietnamese requests for the existing deterministic flow."""
    plain = unaccent(message).strip()
    is_policy_q = bool(re.search(r"\b(?:chinh sach|quy dinh|lam sao|lam the nao|nhu the nao)\b", plain))
    if not is_policy_q and re.search(r"\b(?:huy)\b.*\b(?:lich|dat)\b", plain):
        return "cancel my booking " + message
    if (
        not is_policy_q
        and re.search(r"\b(?:doi|sua|thay doi|chuyen|cap nhat)\b.*\b(?:lich|lich hen|gio|ngay|thong tin|nhan vien|dich vu|dat lich)\b", plain)
    ):
        return "change my booking " + message
    if re.search(r"\b(?:chi nhanh|cua hang)\b.*\b(?:con cho|trong|ranh)\b", plain):
        return "which branch has available slots? " + message
    if re.search(r"\b(?:nhan vien|ky thuat vien)\b.*\b(?:ranh|trong|con cho)\b", plain):
        return ("is any therapist available tomorrow? " if "ngay mai" in plain else "is any therapist available? ") + message
    if re.search(r"\b(?:chi nhanh|cua hang)\b", plain) and re.search(r"\b(?:nao|nhung|xem|liet ke)\b", plain):
        return "show shops " + message
    if re.search(r"\b(?:con cho|gio trong|lich trong)\b", plain):
        return "available slots " + message
    if re.search(r"\b(?:co the|duoc khong)\b.*\b(?:chon nhan vien|phong rieng)\b", plain):
        return "question about service " + message
    if re.search(r"\bphong rieng\b", plain):
        return "question about service " + message
    if re.search(r"\b(?:dat lich|dat cho)\b", plain):
        result = "I want to book a massage"
        if "ngay mai" in plain:
            result += " tomorrow"
        elif "hom nay" in plain:
            result += " today"
        people = re.search(r"\b(\d+)\s*nguoi\b", plain)
        if people:
            result += f" for {people.group(1)} people"
        elif "hai nguoi" in plain:
            result += " for two people"
        clock = re.search(r"\b(?:luc\s*)?(\d{1,2})(?::(\d{2}))?\s*gio\b", plain)
        if clock:
            result += f" at {clock.group(1)}:{clock.group(2) or '00'}"
        duration = re.search(r"\b(\d+)\s*phut\b", plain)
        if duration:
            result += f" {duration.group(1)} minutes"
        return result + " " + message
    if plain in {"chao", "xin chao"}:
        return "hello"
    if plain in {"tam biet", "chao tam biet"}:
        return "goodbye"
    if plain in {"giup", "giup toi", "ban lam duoc gi"}:
        return "help"
    if ("tra cuu" in plain or "kiem tra" in plain or "xem" in plain) and "lich" in plain:
        return "check my booking " + message
    if re.search(r"\b(?:xem|liet ke|co nhung)\b.*\bdich vu\b", plain):
        return "show services " + message
    if plain in {"co", "vang", "dong y", "xac nhan"}:
        return "yes"
    if plain in {"khong", "huy", "thoi"}:
        return "no"
    if plain in {"quay lai", "tro lai"}:
        return "go back"
    if plain in {"bat dau lai", "lam lai", "lam lai tu dau", "bat dau moi"}:
        return "start over"
    result = message
    english_hints = []
    for source, target in (
        ("ngay mai", "tomorrow"), ("sang mai", "tomorrow morning"),
        ("chieu mai", "tomorrow afternoon"), ("hom nay", "today"),
        ("buoi sang", "morning"), ("buoi chieu", "afternoon"),
        ("buoi toi", "evening"), ("hai nguoi", "two people"),
        ("mot nguoi", "one person"), ("phut", "minutes"),
        ("luc", "at"), ("gio", "hour"),
    ):
        if re.search(rf"\b{source}\b", plain):
            english_hints.append(target)
    clock = re.search(r"\b(?:luc\s*)?(\d{1,2})(?::(\d{2}))?\s*(?:gio|h)(?:\s*(sang|trua|chieu|toi|dem|am|pm))?\b", plain)
    if clock and (int(clock.group(1)) >= 8 or clock.group(3)):
        english_hints.append(f"at {clock.group(1)}:{clock.group(2) or '00'}")
    return result + (" " + " ".join(english_hints) if english_hints else "")


VI_REPLIES = {
    "Review your services and total duration, add any extras if you like, then confirm services to continue.": "Vui lòng xem lại dịch vụ và tổng thời lượng, thêm dịch vụ bổ sung nếu muốn, rồi xác nhận dịch vụ để tiếp tục.",
    "Choose a primary service before confirming services.": "Vui lòng chọn dịch vụ chính trước khi xác nhận dịch vụ.",
    "I couldn't verify the current services. Please try again.": "Chưa thể kiểm tra dịch vụ hiện tại. Vui lòng thử lại.",
    "A selected service changed. Please choose its current duration and price.": "Một dịch vụ đã thay đổi. Vui lòng chọn thời lượng và giá hiện tại.",
    "What start time would you like? You can choose the guest count first to see available times.": "Bạn muốn bắt đầu lúc mấy giờ? Bạn có thể chọn số khách trước để xem giờ còn trống.",
    "That choice is no longer offered for this step. Please choose a current option.": "Lựa chọn này không còn phù hợp với bước hiện tại. Vui lòng chọn phương án đang hiển thị.",
    "That branch is no longer available. Please choose another branch.": "Chi nhánh này không còn khả dụng. Vui lòng chọn chi nhánh khác.",
    "Please choose a branch first.": "Vui lòng chọn chi nhánh trước.",
    "Please complete the requested booking change before confirming.": "Vui lòng hoàn tất thay đổi thông tin đặt lịch trước khi xác nhận.",
    "Booking details changed. Please review the latest details before confirming.": "Thông tin đặt lịch đã thay đổi. Vui lòng kiểm tra thông tin mới nhất trước khi xác nhận.",
    "That staff member is unavailable at the selected time.": "Nhân viên đó không còn trống vào giờ đã chọn.",
    "That service or duration is no longer available at this branch.": "Dịch vụ hoặc thời lượng này không còn khả dụng tại chi nhánh đã chọn.",
    "That service price changed. Please choose the updated option.": "Giá dịch vụ đã thay đổi. Vui lòng chọn lại phương án mới.",
    "That date has passed. Please choose another date.": "Ngày đó đã qua. Vui lòng chọn ngày khác.",
    "I couldn't recheck that date. Please try again.": "Hiện chưa kiểm tra lại được ngày này. Vui lòng thử lại.",
    "That date no longer has an available time. Please choose another date.": "Ngày này không còn giờ trống. Vui lòng chọn ngày khác.",
    "I couldn't recheck that time. Please try again.": "Hiện chưa kiểm tra lại được giờ này. Vui lòng thử lại.",
    "That time is no longer available. Please ask me to check times again.": "Giờ này không còn trống. Vui lòng yêu cầu tôi kiểm tra lại giờ.",
    "Welcome! I'm your AI massage booking assistant. I can help you book a massage, check your booking, or answer questions. What would you like to do today?": "Xin chào! Tôi là trợ lý đặt lịch massage. Tôi có thể giúp bạn đặt lịch, tra cứu lịch hẹn hoặc trả lời câu hỏi. Hôm nay bạn cần hỗ trợ gì?",
    "Goodbye! Have a relaxing day.": "Tạm biệt! Chúc bạn một ngày thư giãn.",
    "What date would you like?": "Bạn muốn đặt vào ngày nào?",
    "What date would you like instead?": "Bạn muốn đổi sang ngày nào?",
    "What time would you like instead?": "Bạn muốn đổi sang giờ nào?",
    "What duration would you like?": "Bạn muốn đặt trong bao lâu?",
    "What start time would you like?": "Bạn muốn bắt đầu lúc mấy giờ?",
    "What time would you prefer?": "Bạn muốn đặt vào giờ nào?",
    "For how many people?": "Bạn muốn đặt cho mấy người?",
    "What phone number should we use for the booking?": "Vui lòng cho biết số điện thoại để đặt lịch.",
    "Which shop would you like?": "Bạn muốn đặt tại chi nhánh nào?",
    "Which service would you like?": "Bạn muốn chọn dịch vụ nào?",
    "Which branch would you like to book at?": "Bạn muốn đặt lịch tại chi nhánh nào?",
    "Which service would you like? Please choose a main service below!": "Bạn muốn chọn dịch vụ nào? Hãy chọn một dịch vụ chính bên dưới nhé!",
    "Would you prefer any available staff member or choose one below?": "Bạn muốn chọn nhân viên cụ thể hay để hệ thống chọn nhân viên còn trống?",
    "That staff choice is no longer available. Please choose a current option.": "Nhân viên này không còn trống. Vui lòng chọn lựa chọn hiện có.",
    "That staff choice is no longer available for this booking.": "Lựa chọn nhân viên này không còn phù hợp với lịch đang đặt.",
    "Please choose a listed service by name.": "Vui lòng chọn dịch vụ trong danh sách theo tên.",
    "Main services:": "Dịch vụ chính:",
    "Additional services (after a main service):": "Dịch vụ bổ sung (sau dịch vụ chính):",
    "Please enter a valid date: today, tomorrow, or YYYY-MM-DD.": "Vui lòng nhập ngày hợp lệ: hôm nay, ngày mai hoặc YYYY-MM-DD.",
    "Please enter a valid time, such as 12pm or 23:00.": "Vui lòng nhập giờ hợp lệ, ví dụ 12:00 hoặc 23:00.",
    "Please choose one of the suggested times first.": "Vui lòng chọn một trong các giờ gợi ý trước.",
    "The previous confirmation expired. Your other details are saved. ": "Lượt xác nhận trước đã hết hạn. Các thông tin khác của bạn vẫn được giữ. ",
    "The previous confirmation expired. I rechecked the time. ": "Lượt xác nhận trước đã hết hạn. Tôi đã kiểm tra lại giờ. ",
    "I couldn't check availability right now. Please try again.": "Hiện chưa kiểm tra được giờ trống. Vui lòng thử lại.",
    "Please provide a booking phone number, for example 0901234567.": "Vui lòng cung cấp số điện thoại đặt lịch, ví dụ 0901234567.",
    "That phone number looks incomplete or invalid. Please enter 10-11 digits, for example 0901234567.": "Số điện thoại chưa đủ hoặc chưa đúng định dạng. Vui lòng nhập lại 10-11 chữ số, ví dụ 0901234567.",
    "Please confirm or cancel this booking.":"Vui lòng xác nhận hoặc hủy lịch hẹn này.",
    "Please confirm these booking details or tell me what to change.": "Vui lòng xác nhận thông tin đặt lịch hoặc cho biết điều cần sửa.",
    "Sure. What would you like to change?": "Được. Bạn muốn thay đổi thông tin nào?",
    "I couldn't check shops right now. Your booking details are saved; please try again.": "Hiện chưa kiểm tra được chi nhánh. Thông tin đặt lịch của bạn vẫn được giữ; vui lòng thử lại.",
    "I couldn't check services right now. Your booking details are saved; please try again.": "Hiện chưa kiểm tra được dịch vụ. Thông tin đặt lịch của bạn vẫn được giữ; vui lòng thử lại.",
    "I couldn't check availability right now. Your booking details are saved; please try again.": "Hiện chưa kiểm tra được giờ trống. Thông tin đặt lịch của bạn vẫn được giữ; vui lòng thử lại.",
    "I just need your phone number to check eligibility.": "Vui lòng cho biết số điện thoại để kiểm tra khả năng đặt lịch.",
    "This phone number is eligible to book.": "Số điện thoại này có thể đặt lịch.",
    "Sorry, this phone number is not eligible to book.": "Xin lỗi, số điện thoại này không thể đặt lịch.",
    "Please share the booking phone number. Include the booking code if you have it.": "Vui lòng cho biết số điện thoại đặt lịch và mã đặt lịch nếu bạn có.",
    "I couldn't find a matching booking for that phone number.": "Không tìm thấy lịch hẹn phù hợp với số điện thoại này.",
    "An unexpected error occurred. Please try again later.": "Đã xảy ra lỗi. Vui lòng thử lại sau.",
    "Your previous message is still being processed. Please try again.": "Tin nhắn trước của bạn vẫn đang được xử lý. Vui lòng thử lại.",
    "Here's what I can do:\n- Book a massage (just tell me when and how many people)\n- Look up a booking by phone number (include the booking code if you have it)\n- Answer questions about our services\nWhat would you like to do?": "Tôi có thể giúp bạn:\n- Đặt lịch massage (cho tôi biết thời gian và số người)\n- Tra cứu lịch hẹn bằng số điện thoại (kèm mã đặt lịch nếu có)\n- Giải đáp thắc mắc về dịch vụ\nBạn muốn làm gì?",
    "That booking is already confirmed. Tell me if you'd like to book another visit.": "Lịch hẹn đó đã được xác nhận. Hãy cho tôi biết nếu bạn muốn đặt lịch khác.",
    "I couldn't refresh staff choices. Please try again.": "Không cập nhật được danh sách nhân viên. Vui lòng thử lại.",
    "Please name a listed course or add-on to add.": "Vui lòng chọn một dịch vụ hoặc dịch vụ bổ sung trong danh sách.",
    "That course is already selected. Choose a different course or add-on.": "Bạn đã chọn dịch vụ này. Vui lòng chọn dịch vụ khác.",
    "Choose the main course duration first, then add another course or add-on.": "Hãy chọn thời lượng dịch vụ chính trước, rồi thêm dịch vụ khác nếu muốn.",
    "That is an add-on. Choose a main course first; you can add it afterward.": "Đây là dịch vụ bổ sung. Hãy chọn dịch vụ chính trước, rồi thêm dịch vụ này sau.",
    "Please choose any staff member, an offered gender, or a listed staff member by name or ID.": "Vui lòng chọn bất kỳ nhân viên nào, giới tính được hỗ trợ, hoặc nhân viên trong danh sách theo tên hay mã.",
    "No staff member of that gender is available at this time.": "Không có nhân viên theo giới tính bạn chọn còn trống vào giờ này.",
    "More than one available staff member matches. Please use a full name or ID.": "Có nhiều nhân viên phù hợp. Vui lòng dùng tên đầy đủ hoặc mã nhân viên.",
    "That staff member is not available at the selected time.": "Nhân viên đó không còn trống vào giờ đã chọn.",
    "I couldn't check that staff choice right now. Please try again.": "Hiện chưa kiểm tra được nhân viên đã chọn. Vui lòng thử lại.",
    "I couldn't recheck that time right now. Please confirm again in a moment.": "Hiện chưa kiểm tra lại được giờ này. Vui lòng xác nhận lại sau ít phút.",
    "I couldn't verify the slot. Please try confirming again.": "Chưa xác minh được giờ trống. Vui lòng xác nhận lại.",
    "The booking was not completed, and I couldn't refresh availability. Please ask me to check times again.": "Chưa hoàn tất đặt lịch và chưa cập nhật được giờ trống. Vui lòng yêu cầu tôi kiểm tra lại giờ.",
    "The booking was not completed. I couldn't refresh availability; please try again.": "Chưa hoàn tất đặt lịch. Không cập nhật được giờ trống; vui lòng thử lại.",
    "The booking was not completed. Please review the details before trying again.": "Chưa hoàn tất đặt lịch. Vui lòng kiểm tra thông tin trước khi thử lại.",
    "I couldn't verify the booking result. Please check your booking by phone before trying again.": "Chưa xác minh được kết quả đặt lịch. Vui lòng tra cứu bằng số điện thoại trước khi thử lại.",
    "That date has passed. What date would you like instead?": "Ngày đó đã qua. Bạn muốn chọn ngày nào khác?",
    "No booking change was submitted.": "Chưa gửi yêu cầu đổi lịch.",
    "Please confirm or decline this booking change.": "Vui lòng xác nhận hoặc từ chối thay đổi lịch hẹn.",
    "I couldn't verify the booking change. Please check its status before trying again.": "Chưa xác minh được việc đổi lịch. Vui lòng kiểm tra trạng thái trước khi thử lại.",
    "I couldn't send a verification code right now. Please try again later.": "Hiện chưa gửi được mã xác minh. Vui lòng thử lại sau.",
    "I couldn't find a matching booking for this verified phone. Check the booking code.": "Không tìm thấy lịch hẹn phù hợp với số điện thoại đã xác minh. Vui lòng kiểm tra mã đặt lịch.",
    "That verification code was invalid or expired. Please ask me to check the booking again.": "Mã xác minh không hợp lệ hoặc đã hết hạn. Vui lòng yêu cầu tôi tra cứu lại lịch hẹn.",
    "That verification code was invalid or expired. Please enter a valid 6-digit code.": "Mã xác minh không hợp lệ hoặc đã hết hạn. Vui lòng nhập mã 6 chữ số hợp lệ.",
    "Please enter the 6-digit verification code sent to your phone.": "Vui lòng nhập mã xác minh 6 chữ số đã gửi đến số điện thoại của bạn.",
    "Phone number verified successfully. ": "Xác minh số điện thoại thành công. ",
    "The previous confirmation expired. I rechecked the time. ": "Xác nhận trước đã hết hạn. Tôi đã kiểm tra lại giờ hẹn. ",
    "Could not send verification code right now. Please try again shortly.": "Hiện chưa gửi được mã xác minh. Vui lòng thử lại sau ít phút.",
    "I couldn't verify that live shop information right now. Please try again shortly.": "Hiện chưa xác minh được thông tin chi nhánh. Vui lòng thử lại sau ít phút.",
    "I don't have a knowledge base configured, so I can't answer that yet.": "Tôi chưa có dữ liệu để trả lời câu hỏi này.",
    "I couldn't search our knowledge base right now. Please try again shortly.": "Hiện chưa tra cứu được thông tin. Vui lòng thử lại sau ít phút.",
    "I couldn't find a reliable answer in our knowledge base. Please ask the shop directly.": "Tôi chưa tìm thấy câu trả lời đáng tin cậy. Vui lòng hỏi trực tiếp chi nhánh.",
    "I can't verify treatment effects or personal medical suitability from our knowledge base. Please consult a qualified clinician.": "Tôi không thể xác minh hiệu quả điều trị hoặc mức độ phù hợp với sức khỏe của bạn. Vui lòng hỏi chuyên gia y tế.",
    "Sure, let's start over. ": "Được, chúng ta bắt đầu lại. ",
    "For your booking: ": "Về lịch hẹn của bạn: ",
    "According to our knowledge base: ": "Theo thông tin hiện có: ",
    "Source: ": "Nguồn: ",
}

VI_REPLIES.update({
    "Let's find a shop. ": "Hãy chọn chi nhánh. ",
    "I need a shop first. ": "Trước tiên, vui lòng chọn chi nhánh. ",
    "I need a service first. ": "Trước tiên, vui lòng chọn dịch vụ. ",
    "Here are our shops:\n": "Các chi nhánh hiện có:\n",
    "Here are the services:\n": "Các dịch vụ hiện có:\n",
    "Which one would you like?": "Bạn muốn chọn mục nào?",
    "Choose a main course first; you can add other courses or add-ons afterward.": "Hãy chọn dịch vụ chính trước; sau đó bạn có thể thêm dịch vụ khác.",
    "main course": "dịch vụ chính",
    "optional add-on": "dịch vụ bổ sung",
    "I still need: ": "Tôi còn cần: ",
    "To find a slot, I need: ": "Để tìm giờ trống, tôi cần: ",
    "Nearby available times: ": "Các giờ còn trống gần đó: ",
    "Choose one or suggest another time.": "Hãy chọn một giờ hoặc đề xuất giờ khác.",
    "Other available times: ": "Các giờ trống khác: ",
    "Would another time or date work?": "Bạn có thể chọn giờ hoặc ngày khác không?",
    "Which works for you?": "Giờ nào phù hợp với bạn?",
    "Please choose another date.": "Vui lòng chọn ngày khác.",
    "Shall I book it?": "Tôi xác nhận đặt lịch nhé?",
    "Shall I submit this change?": "Tôi gửi yêu cầu thay đổi này nhé?",
    "Please correct the details before confirming again.": "Vui lòng sửa thông tin trước khi xác nhận lại.",
    "Assigned staff member: ": "Nhân viên được phân: ",
    "Assigned staff members: ": "Các nhân viên được phân: ",
    "Booking ID: ": "Mã nội bộ lịch hẹn: ",
    "Status: ": "Trạng thái: ",
    "Your appointment slot is temporarily reserved. Code: ": "Lịch hẹn của bạn đã được giữ chỗ tạm thời. Mã: ",
    "Transfer reference: ": "Nội dung chuyển khoản: ",
    "Please complete the bank transfer via QR on the payment page (": "Vui lòng hoàn tất chuyển khoản ngân hàng qua mã QR tại trang thanh toán (",
    ") within 10 minutes.": ") trong vòng 10 phút.",
    "PENDING_PAYMENT.": "Chờ thanh toán.",
    "CONFIRMED.": "Đã xác nhận.",
    "EXPIRED.": "Đã hết hạn.",
    "CANCELLED.": "Đã hủy.",
    "Booked.": "Đã đặt lịch.",
    "CheckedIn.": "Đã nhận khách.",
    "CheckedOut.": "Đã hoàn tất.",
    "Cancelled.": "Đã hủy.",
    "The booking was not cancelled: ": "Chưa hủy được lịch hẹn: ",
    "The booking was not updated: ": "Chưa cập nhật được lịch hẹn: ",
    "Please confirm changing booking ": "Vui lòng xác nhận đổi lịch hẹn ",
    "Please confirm cancellation of booking ": "Vui lòng xác nhận hủy lịch hẹn ",
    " is no longer available.": " đã hết chỗ.",
    " is unavailable.": " không còn trống.",
    "Flask confirmed booking ": "Đã xác nhận lịch hẹn ",
    " was cancelled.": " đã được hủy.",
    " was updated.": " đã được cập nhật.",
    "I'm not sure I understand. You can ask me things like:\n- 'Book a massage for 2 people tomorrow at 3pm'\n- 'Show me shops'\n- 'Help'\n- 'Goodbye'\nWhat would you like to do?": "Tôi chưa hiểu ý bạn. Bạn có thể hỏi, chẳng hạn:\n- 'Đặt massage cho 2 người vào 15:00 ngày mai'\n- 'Cho tôi xem các chi nhánh'\n- 'Giúp tôi'\nBạn muốn làm gì?",
    "Booking not submitted. Choose a time to continue.": "Chưa gửi yêu cầu đặt lịch. Vui lòng chọn giờ để tiếp tục.",
    "Choose an exact option for ": "Vui lòng chọn một thời lượng cụ thể cho ",
    "Flask confirmed your booking. Code: ": "Đã xác nhận lịch hẹn. Mã: ",
    "I've sent a six-digit verification code to your phone. Please enter it.": "Đã gửi mã xác minh 6 chữ số cho số điện thoại của bạn. Vui lòng nhập mã này.",
    "I couldn't check that booking right now. Please ask me to check again.": "Hiện chưa kiểm tra được lịch hẹn đó. Vui lòng yêu cầu tôi kiểm tra lại.",
    "I couldn't find a current bookable price for that service at ": "Không tìm thấy giá hiện tại có thể đặt cho dịch vụ đó tại ",
    "I couldn't find a time matching ": "Không tìm thấy giờ phù hợp với ",
    "I couldn't find any shops available right now.": "Hiện không tìm thấy chi nhánh nào có thể đặt lịch.",
    "I couldn't find that service.": "Không tìm thấy dịch vụ đó.",
    "I couldn't find that shop.": "Không tìm thấy chi nhánh đó.",
    "I couldn't verify a shop for that question right now.": "Hiện chưa xác minh được chi nhánh liên quan đến câu hỏi đó.",
    "I couldn't verify that booking yet. Please contact the shop before trying to book the same visit again.": "Chưa xác minh được lịch hẹn đó. Vui lòng liên hệ chi nhánh trước khi đặt lại cùng lịch.",
    "I couldn't verify whether your booking was created. Please ask me to check your booking by phone before trying again.": "Chưa xác minh được lịch hẹn đã tạo hay chưa. Hãy tra cứu bằng số điện thoại trước khi thử lại.",
    "I found a booking matching those details, but I can't tell whether the timed-out request created it. Please use the booking code below or contact the shop before trying to book again.": "Tôi tìm thấy lịch hẹn phù hợp, nhưng chưa thể xác định yêu cầu hết thời gian chờ có tạo lịch này hay không. Hãy dùng mã bên dưới hoặc liên hệ chi nhánh trước khi đặt lại.",
    "No main courses are bookable at that shop right now.": "Hiện chi nhánh đó không có dịch vụ chính nào có thể đặt.",
    "Okay, choose a different time.": "Được, hãy chọn giờ khác.",
    "Please share the phone number used for your booking.": "Vui lòng cung cấp số điện thoại bạn đã dùng để đặt lịch.",
    "I couldn't find any eligible bookings for this verified phone number.": "Không tìm thấy lịch hẹn hợp lệ nào cho số điện thoại đã xác minh này.",
    "I couldn't find a matching booking for that phone number.": "Không tìm thấy lịch hẹn nào phù hợp với số điện thoại đó.",
    "That option wasn't listed. Please choose one of the option numbers shown.": "Lựa chọn đó không có trong danh sách. Vui lòng chọn một trong các số thứ tự đã hiển thị.",
    "Phone verification expired. Please ask me to check the booking again.": "Xác minh số điện thoại đã hết hạn. Vui lòng yêu cầu tôi tra cứu lại lịch hẹn.",
    "Please check whether that booking was created before starting another. You can ask me to check your booking by phone.": "Vui lòng kiểm tra lịch hẹn đó đã được tạo hay chưa trước khi đặt lại. Tôi có thể tra cứu bằng số điện thoại.",
    "Please choose an available time first.": "Vui lòng chọn giờ còn trống trước.",
    "Please choose an option number so I can recheck the exact choice.": "Vui lòng chọn số thứ tự để tôi kiểm tra lại lựa chọn đó.",
    "That option wasn't listed. Please choose one of the option numbers shown.": "Lựa chọn đó không có trong danh sách. Vui lòng chọn một số thứ tự đã hiển thị.",
    "That option is no longer available. Please ask me to check availability again.": "Lựa chọn đó không còn trống. Vui lòng yêu cầu tôi kiểm tra lại giờ trống.",
    "I couldn't recheck that option. Please ask me to check availability again.": "Tôi chưa kiểm tra lại được lựa chọn đó. Vui lòng yêu cầu tôi kiểm tra lại giờ trống.",
    "Please choose an available time or another date.": "Vui lòng chọn giờ còn trống hoặc ngày khác.",
    "Please choose the booking code to ": "Vui lòng chọn mã đặt lịch để ",
    "Please confirm cancellation of booking ": "Vui lòng xác nhận hủy lịch hẹn ",
    "Please confirm changing booking ": "Vui lòng xác nhận đổi lịch hẹn ",
    "Please confirm or cancel the pending action.": "Vui lòng xác nhận hoặc hủy yêu cầu đang chờ.",
    "Please reply with the six-digit verification code sent to that phone.": "Vui lòng nhập mã xác minh sáu chữ số đã gửi đến số điện thoại đó.",
    "Please use a number greater than zero.": "Vui lòng nhập số lớn hơn không.",
    "Sorry, I couldn't check eligibility. ": "Xin lỗi, tôi chưa kiểm tra được điều kiện đặt lịch. ",
    "Sorry, I couldn't fetch the courses. ": "Xin lỗi, tôi chưa tải được dịch vụ. ",
    "Sorry, I couldn't fetch the shops right now. ": "Xin lỗi, hiện chưa tải được chi nhánh. ",
    "Sorry, I couldn't find slots. ": "Xin lỗi, tôi chưa tìm được giờ trống. ",
    "Sorry, I couldn't look that up. ": "Xin lỗi, tôi chưa tra cứu được thông tin đó. ",
    "Tell me the new date or exact start time. For course, duration, or therapist changes, use the verified booking edit form.": "Hãy cho tôi biết ngày hoặc giờ bắt đầu mới. Để đổi dịch vụ, thời lượng hoặc nhân viên, hãy dùng biểu mẫu đổi lịch đã xác minh.",
    "That could match more than one service.": "Có nhiều dịch vụ phù hợp với lựa chọn này.",
    "That could match more than one shop.": "Có nhiều chi nhánh phù hợp với lựa chọn này.",
    "That duration isn't available. ": "Thời lượng đó không có sẵn. ",
    "That staff member is unavailable at the selected time.": "Nhân viên đã chọn không còn trống vào giờ này.",
    "That time is no longer available.": "Giờ đó đã hết chỗ.",
    "The booking was not created. Flask rejected the request: ": "Chưa tạo được lịch hẹn. Hệ thống từ chối yêu cầu: ",
    "The current listing shows ": "Danh sách hiện tại cho thấy ",
    "The selected slot could not be booked.": "Không thể đặt giờ đã chọn.",
    "What duration would you like for ": "Bạn muốn chọn thời lượng nào cho ",
    "What phone number should we use?": "Vui lòng cho biết số điện thoại.",
    "What time or date would you prefer?": "Bạn muốn chọn ngày hoặc giờ nào?",
    "Which of those available times works for you?": "Giờ trống nào phù hợp với bạn?",
    "Which shop do you mean? Available shops: ": "Bạn muốn chọn chi nhánh nào? Các chi nhánh hiện có: ",
    "Your selected courses total ": "Tổng thời lượng dịch vụ đã chọn là ",
    "Nearest available times: ": "Các giờ trống gần nhất: ",
})


def localize_reply(message: str, locale: str) -> str:
    if locale != "vi":
        return message
    for prefix in (
        "The previous confirmation expired. I rechecked the time. ",
        "The previous confirmation expired. Your other details are saved. ",
    ):
        if message.startswith(prefix):
            return VI_REPLIES[prefix] + localize_reply(message[len(prefix):], locale)
    if "\n\nFor your booking: " in message:
        information, prompt = message.rsplit("\n\nFor your booking: ", 1)
        return localize_reply(information, "vi") + "\n\nVề lịch hẹn của bạn: " + localize_reply(prompt, "vi")
    offered_time = re.fullmatch(r"Would you like (\d{2}:\d{2})\?", message)
    if offered_time:
        return f"Bạn muốn chọn giờ {offered_time.group(1)} chứ?"
    duration_prompt = re.fullmatch(r"(That duration isn't available\. )?What duration would you like for (.+)\? Available: (.+) minutes\.", message)
    if duration_prompt:
        invalid, course, choices = duration_prompt.groups()
        prefix = "Thời lượng đó không có. " if invalid else ""
        return f"{prefix}Bạn muốn chọn thời lượng nào cho {course}? Hiện có: {choices} phút."
    branch_changed = re.fullmatch(r"Branch changed to (.+?)\. Available services:\n(.+)\nWhich service would you like\?", message, re.DOTALL)
    if branch_changed:
        shop, catalog = branch_changed.groups()
        return f"Đã đổi sang chi nhánh {shop}. Các dịch vụ hiện có:\n{catalog.replace(' min, ', ' phút, ')}\nBạn muốn chọn dịch vụ nào?"
    if message.startswith("Branch changed to "):
        prefix, _, rest = message.partition(". ")
        return "Đã đổi sang chi nhánh " + prefix.removeprefix("Branch changed to ") + ". " + localize_reply(rest, "vi")
    if message.startswith("Service changed to "):
        prefix, _, rest = message.partition(". ")
        return "Đã đổi sang dịch vụ " + prefix.removeprefix("Service changed to ") + ". " + localize_reply(rest, "vi")
    if message.startswith("Which branch would you like? "):
        return message.replace("Which branch would you like? ", "Bạn muốn đổi sang chi nhánh nào? ", 1)
    if message.startswith("Which service would you like? ") and not message.startswith("Which service would you like? Please choose a main service below!"):
        return message.replace("Which service would you like? ", "Bạn muốn đổi sang dịch vụ nào? ", 1)
    if message.startswith("The booking is already at "):
        prefix, separator, rest = message.partition(". ")
        translated = "Lịch hẹn đã chọn chi nhánh " + prefix.removeprefix("The booking is already at ")
        return translated + (". " + localize_reply(rest, "vi") if separator else "")
    if message.startswith("I couldn't verify") and "Your previous booking details remain unchanged." in message:
        return "Hiện tôi chưa xác minh được thay đổi này. Thông tin đặt lịch trước đó không thay đổi."
    inquiry = localize_information_reply(message)
    if inquiry is not None:
        return inquiry
    if verified_mod := re.fullmatch(r"Booking (\S+) \((.+)\) is verified\. What would you like to change \(new date or exact start time\)\?", message):
        return f"Đã xác minh lịch hẹn {verified_mod.group(1)} ({verified_mod.group(2)}). Bạn muốn thay đổi thông tin gì (ngày mới hoặc giờ bắt đầu cụ thể)?"
    if message == "Tell me the new date or exact start time. For course, duration, or therapist changes, use the verified booking edit form.":
        return "Vui lòng cho biết ngày mới hoặc giờ bắt đầu cụ thể bạn muốn đổi. Nếu cần thay đổi dịch vụ, thời lượng hoặc nhân viên, vui lòng sử dụng biểu mẫu chỉnh sửa lịch hẹn đã xác minh."
    if message == "Changing the branch or guest count on an existing booking is not supported. You can change the date or time, or cancel and create a new booking.":
        return "Hệ thống chưa hỗ trợ đổi chi nhánh hoặc số khách trên lịch hẹn đã tạo. Bạn có thể đổi ngày/giờ, hoặc hủy lịch này để đặt lịch mới."
    if no_date := re.fullmatch(r"No eligible bookings were found on (\d{4}-\d{2}-\d{2})\. Would you like to check another date\?", message):
        return f"Không tìm thấy lịch hẹn hợp lệ nào vào ngày {no_date.group(1)}. Bạn có muốn kiểm tra ngày khác không?"
    if multi_year := re.fullmatch(r"Multiple years match that date \((.+?)\)\. Which exact date do you mean\?", message):
        return f"Có nhiều năm trùng với ngày đó ({multi_year.group(1)}). Bạn muốn chọn chính xác ngày nào?"
    if not_done := re.fullmatch(r"The booking was not (cancelled|updated): (.+)", message):
        verb_vi = "hủy" if not_done.group(1) == "cancelled" else "cập nhật"
        return f"Không thể {verb_vi} lịch hẹn: {not_done.group(2)}"
    if message.startswith("I found ") and "Please select an option number:\n" in message:
        header, _, body = message.partition("\n")
        action_vi = "hủy" if "to cancel" in header else "thay đổi"
        count_match = re.search(r"I found (\d+) eligible bookings", header)
        count = count_match.group(1) if count_match else ""
        return f"Tôi tìm thấy {count} lịch hẹn hợp lệ để {action_vi}. Vui lòng chọn số thứ tự:\n{body}"
    if message.startswith("Please confirm cancellation of booking "):
        return message.replace("Please confirm cancellation of booking ", "Vui lòng xác nhận hủy lịch hẹn ", 1).replace(
            "Cancellation policy: free cancellation applies 2 hours or more before the start time (paid bookings are refunded in full); cancelling within 2 hours is recorded as a late cancellation. Shall I cancel this booking?",
            "Chính sách hủy: miễn phí hủy nếu báo trước từ 2 giờ trở lên (đơn đã thanh toán sẽ được hoàn tiền đầy đủ); hủy trong vòng dưới 2 giờ sẽ được ghi nhận là hủy muộn. Bạn có chắc chắn muốn hủy lịch hẹn này không?",
        )
    if message in VI_REPLIES:
        return VI_REPLIES[message]
    marker = " These choices were available when checked, but may change:"
    if marker in message:
        reason, choices = message.split(marker, 1)
        reason_vi = localize_reply(reason, "vi")
        reason_vi = re.sub(
            r"I couldn't find a time matching (.+) on (\d{4}-\d{2}-\d{2})\.",
            r"Tôi chưa tìm thấy giờ phù hợp với \1 vào ngày \2.", reason_vi,
        )
        result = choices
        for source, target in (
            (" on ", " ngày "), (" minutes, ", " phút, "),
            (" guests, ", " khách, "), (" guest, ", " khách, "),
            (" VND per guest ", " VND mỗi khách "),
            ("same booking details; different time", "giữ thông tin đặt lịch; đổi giờ"),
            ("staff preference: ", "ưu tiên nhân viên: "),
            ("branch: ", "chi nhánh: "), ("service: ", "dịch vụ: "),
            ("date: ", "ngày: "), ("duration: ", "thời lượng: "),
            ("guests: ", "số khách: "), ("staff: ", "nhân viên: "),
            ("price: ", "giá: "), (" instead of ", " thay vì "),
            (" minutes", " phút"),
            ("Choose an option number. I will recheck it before asking you to confirm.",
             "Vui lòng chọn số thứ tự. Tôi sẽ kiểm tra lại trước khi yêu cầu bạn xác nhận."),
        ):
            result = result.replace(source, target)
        return reason_vi + " Các lựa chọn này còn trống khi kiểm tra nhưng có thể thay đổi:" + result
    validation = re.fullmatch(r"The booking was not created: (.+) Please correct the details before confirming again\.", message)
    if validation:
        reason = unaccent(validation.group(1))
        if "phone" in reason:
            detail = "Số điện thoại không hợp lệ."
        elif "date" in reason:
            detail = "Ngày đặt lịch không hợp lệ."
        elif "duration" in reason or "course" in reason or "service" in reason:
            detail = "Vui lòng kiểm tra dịch vụ và thời lượng đã chọn."
        elif "therapist" in reason or "staff" in reason:
            detail = "Nhân viên đã chọn không còn phù hợp hoặc không còn trống lịch."
        elif "people" in reason or "guest" in reason:
            detail = "Số khách không hợp lệ."
        else:
            detail = "Vui lòng kiểm tra thông tin đặt lịch."
        return f"Chưa tạo được lịch hẹn. {detail} Vui lòng sửa thông tin trước khi xác nhận lại."
    detailed_offer = re.fullmatch(
        r"(.+) at (.+): (\d{2}:\d{2}) on (\d{4}-\d{2}-\d{2}) is available for (\d+) people and (\d+) minutes(?:, with (.+))?\. Confirm this slot\?",
        message,
    )
    if detailed_offer:
        course, shop, start, day, people, minutes, staff = detailed_offer.groups()
        staff_text = f", nhân viên {staff}" if staff else ""
        return (f"{course} tại {shop}: Giờ {start} ngày {day} còn trống cho "
                f"{people} người trong {minutes} phút{staff_text}. Bạn xác nhận giờ này nhé?")
    slot_offer = re.fullmatch(r"(\d{2}:\d{2}) on (\d{4}-\d{2}-\d{2}) is available for (\d+) people and (\d+) minutes\. Confirm this slot\?", message)
    if slot_offer:
        start, day, people, minutes = slot_offer.groups()
        return f"Giờ {start} ngày {day} còn trống cho {people} người trong {minutes} phút. Bạn xác nhận giờ này nhé?"
    staff_offer = re.fullmatch(r"For (\d{2}:\d{2}), would you prefer any staff member, (.+), or one of: (.+)\?", message)
    if staff_offer:
        start, genders, names = staff_offer.groups()
        genders = genders.replace("Female", "nữ").replace("Male", "nam")
        return f"Lúc {start}, bạn muốn chọn nhân viên bất kỳ, nhân viên {genders}, hay một trong các nhân viên sau: {names}?"
    otp_sent = re.fullmatch(
        r"I've sent a 6-digit verification code to (.+)\. Please enter the code to verify your phone number and continue booking\.",
        message,
    )
    if otp_sent:
        return f"Tôi đã gửi mã xác minh 6 chữ số đến số {otp_sent.group(1)}. Vui lòng nhập mã để xác minh số điện thoại và tiếp tục đặt lịch."
    if "Please confirm booking: " in message:
        prefix, body = message.split("Please confirm booking: ", 1)
        result = "Vui lòng xác nhận lịch hẹn: " + body
        for source, target in (
            (" at ", " tại "), (" on ", " ngày "), (" for ", " cho "),
            (" people, ", " người, "), (" minutes, ", " phút, "),
            ("original price ", "giá gốc "), ("loyalty rank ", "hạng thành viên "),
            ("% discount: ", "% ưu đãi: "), ("0% discount", "ưu đãi 0%"),
            ("final price ", "thành tiền "), ("total ", "tổng tiền "),
            ("staff member ", "nhân viên "), ("phone ", "số điện thoại "), (" min", " phút"),
        ):
            result = result.replace(source, target)
        result = result.replace("Shall I book it?", "Tôi xác nhận đặt lịch nhé?")
        for en_p, vi_p in (
            ("Phone number verified successfully. ", "Xác minh số điện thoại thành công. "),
            ("The previous confirmation expired. I rechecked the time. ", "Xác nhận trước đã hết hạn. Tôi đã kiểm tra lại giờ hẹn. "),
        ):
            prefix = prefix.replace(en_p, vi_p)
        return prefix + result
    slot_absent = re.fullmatch(r"No slots are available on (\d{4}-\d{2}-\d{2}) for (\d+) people\. Please choose another date\.", message)
    if slot_absent:
        day, people = slot_absent.groups()
        return f"Không có giờ trống ngày {day} cho {people} người. Vui lòng chọn ngày khác."
    preferred = re.fullmatch(r"Available (morning|afternoon|evening|tonight) times: (.+)\. Which works for you\?", message)
    if preferred:
        part, times = preferred.groups()
        labels = {"morning": "buổi sáng", "afternoon": "buổi chiều", "evening": "buổi tối", "tonight": "tối nay"}
        return f"Các giờ còn trống {labels[part]}: {times}. Giờ nào phù hợp với bạn?"
    result = message
    for english, vietnamese in sorted(VI_REPLIES.items(), key=lambda item: -len(item[0])):
        result = result.replace(english, vietnamese)
    if "Hãy chọn một dịch vụ chính bên dưới nhé!" in result:
        result = result.replace(" min — ", " phút — ")
    return result


def localize_information_reply(message: str) -> str | None:
    """Translate deterministic inquiry templates without altering catalog values."""
    if message.startswith("According to our knowledge base: ") and "\n\nSource: " in message:
        evidence, source = message.split("\n\nSource: ", 1)
        known = {
            "Accepted payment methods": "Các phương thức thanh toán được chấp nhận chưa được công bố. Vui lòng hỏi trực tiếp chi nhánh.",
            "A late-arrival grace period": "Chưa có quy định công bố về thời gian đến muộn, rút ngắn dịch vụ hoặc phí đến muộn. Vui lòng liên hệ chi nhánh.",
            "A walk-in policy": "Chưa có chính sách khách đến không đặt trước được công bố. Vui lòng liên hệ chi nhánh trước khi đến.",
            "No business-specific preparation instructions": "Chưa có hướng dẫn chuẩn bị riêng cho dịch vụ được công bố. Vui lòng hỏi chi nhánh.",
            "A cancellation deadline": "Chưa có quy định công bố về hạn hủy, phí hủy hoặc hoàn tiền. Vui lòng hỏi trực tiếp chi nhánh.",
        }
        for marker, translation in known.items():
            if marker in evidence:
                return f"Theo cơ sở kiến thức: {translation}\n\nNguồn: {source}"
    exact = {
        "I couldn't identify that information request.": "Tôi chưa xác định được thông tin bạn cần.",
        "I couldn't verify that business information right now. Please try again shortly.": "Hiện tôi chưa kiểm tra được thông tin này. Vui lòng thử lại sau.",
        "I couldn't verify that course in the current branch catalog.": "Tôi chưa xác minh được dịch vụ đó trong danh mục của chi nhánh hiện tại.",
        "No bookable courses are currently listed for that branch.": "Hiện chi nhánh này chưa có dịch vụ nào có thể đặt.",
        "What date should I check? You can say tomorrow or give YYYY-MM-DD.": "Bạn muốn kiểm tra ngày nào? Có thể nói ngày mai hoặc nhập YYYY-MM-DD.",
        "Which two courses would you like to compare?": "Bạn muốn so sánh hai dịch vụ nào?",
    }
    if message in exact:
        return exact[message]
    if message.startswith("To book, choose a branch, bookable main course"):
        return ("Để đặt lịch, hãy chọn chi nhánh, dịch vụ chính, thời lượng, ngày, giờ và số khách. "
                "Đặt lịch nhóm cần đủ nhân viên và giường còn trống. Bạn có thể yêu cầu một kỹ thuật viên cụ thể "
                "cho một khách khi người đó còn trống vào giờ đã chọn. Chỉ tạo lịch sau khi bạn xác nhận "
                "và hệ thống chấp nhận yêu cầu.")
    if message.startswith("Our open branches:\n"):
        return message.replace("Our open branches:", "Các chi nhánh đang mở:", 1)
    if message.startswith("Public therapist profiles at "):
        return message.replace("Public therapist profiles at ", "Thông tin kỹ thuật viên công khai tại ", 1)
    if message.startswith("Available ") and "starts at" in message:
        result = message.replace("Available ", "Các giờ bắt đầu còn trống cho ", 1)
        return result.replace("-minute starts at ", " phút tại ").replace(" on ", " ngày ").replace(
            " (subject to change):", " (có thể thay đổi):"
        ).replace("no available slots shown", "không có giờ trống được hiển thị")
    if message.startswith("Available ") and "guest(s)" in message:
        return message.replace("Available ", "Các giờ bắt đầu còn trống cho ", 1).replace(
            "-minute starts for ", " phút, ").replace(" guest(s) at ", " khách tại ").replace(
            " on ", " ngày ").replace("none shown", "không có").replace(
            "Availability may change before booking.", "Giờ trống có thể thay đổi trước khi đặt lịch."
        )
    if " at " in message and ("(main course)" in message or "(add-on)" in message):
        return message.replace(" at ", " tại ").replace("(main course)", "(dịch vụ chính)").replace(
            "(add-on)", "(dịch vụ bổ sung)").replace("Description is not published.", "Chưa có mô tả.").replace(
            " min — ", " phút — "
        )
    if message.startswith("Which branch do you mean?"):
        return message.replace("Which branch do you mean?", "Bạn muốn hỏi chi nhánh nào?", 1)
    return None


_VI_DIGITS = {
    "khong": 0, "mot": 1, "hai": 2, "ba": 3, "bon": 4, "tu": 4,
    "nam": 5, "lam": 5, "sau": 6, "bay": 7, "tam": 8, "chin": 9,
}
_VI_NUMBER_WORDS = set(_VI_DIGITS) | {"muoi", "linh", "le"}
_VI_COUNTED = {"gio", "h", "phut", "nguoi", "khach", "ngay", "thang"}


def _vi_number(words: list[str]) -> int | None:
    """Value of a spoken Vietnamese number from 0 to 99, or None if it is not one."""
    if not words or len(words) > 4:
        return None
    if words[0] == "muoi":
        rest = words[1:]
        return 10 + _VI_DIGITS[rest[0]] if len(rest) == 1 and rest[0] in _VI_DIGITS else (10 if not rest else None)
    if words[0] in {"linh", "le"} or words[0] not in _VI_DIGITS:
        return None
    tens = _VI_DIGITS[words[0]]
    if len(words) == 1:
        return tens
    if words[1] == "muoi":
        rest = words[2:]
        if not rest:
            return tens * 10
        return tens * 10 + _VI_DIGITS[rest[0]] if len(rest) == 1 and rest[0] in _VI_DIGITS else None
    return None


_PHONE_UNIT_AFTER = re.compile(r"^\s*(?:gio|h\b|phut|nguoi|khach|am\b|pm\b|ngay|thang)", re.IGNORECASE)
_PHONE_DIGITISH = re.compile(r"^\+?\d+[.,\-]?$")


def _words_to_phone_digits(text: str) -> str:
    """Spelled-out digits ("không chín một một ...") become digits, but only inside a long
    run (9+ digits) so ordinary words such as "năm" or "ba" are left alone."""
    tokens = re.split(r"(\s+)", text)
    idx = [i for i, t in enumerate(tokens) if t and not t.isspace()]

    def digit_count(token: str) -> int:
        plain = re.sub(r"[^\w]", "", unaccent(token)).lower()
        if plain in _VI_DIGITS:
            return 1
        return len(re.sub(r"\D", "", token)) if _PHONE_DIGITISH.match(token) else 0

    pos = 0
    while pos < len(idx):
        if digit_count(tokens[idx[pos]]) == 0:
            pos += 1
            continue
        start = pos
        while pos < len(idx) and digit_count(tokens[idx[pos]]) > 0:
            pos += 1
        run = idx[start:pos]
        if sum(digit_count(tokens[i]) for i in run) >= 9:
            for i in run:
                plain = re.sub(r"[^\w]", "", unaccent(tokens[i])).lower()
                if plain in _VI_DIGITS:
                    tokens[i] = str(_VI_DIGITS[plain])
    return "".join(tokens)


def normalize_phone_numbers(text: str) -> str:
    """Join a phone number that speech-to-text or the customer split into pieces.

    "0911 33333", "0911.333.33", "09 11 33 33 33" and "không chín một một ..." all become
    "091133333". Only runs that start with 0, 84 or +84 and hold 9-15 digits are joined, so
    dates, times and counts stay as they are. The length is *not* checked here: a number
    with the wrong number of digits is left joined so the booking flow can ask again.
    """
    text = _words_to_phone_digits(text)

    def join(match: re.Match[str]) -> str:
        raw = match.group(0)
        groups = [g for g in re.split(r"[ .,\-]+", raw) if g]
        tail = text[match.end():]
        # "0911 33333 10 giờ": the trailing "10" belongs to the time, not the phone.
        if len(groups) > 2 and len(groups[-1]) <= 2 and _PHONE_UNIT_AFTER.match(unaccent(tail)):
            tail_group = groups.pop()
            rest = " " + tail_group
        else:
            rest = ""
        digits = "".join(groups)
        bare = digits.lstrip("+")
        if not (digits.startswith("0") or bare.startswith("84")) or not 9 <= len(bare) <= 15:
            return raw
        return digits + rest

    return re.sub(r"(?<![\w+])\+?\d(?:[ .,\-]{0,2}\d){7,16}(?!\d)", join, text)


def looks_like_phone_attempt(text: str) -> bool:
    """True when the message holds a long digit run that is probably a phone number."""
    for match in re.finditer(r"(?<![\w+])\+?\d(?:[ .,\-]{0,2}\d){5,}", normalize_phone_numbers(text)):
        digits = re.sub(r"\D", "", match.group(0))
        if digits.startswith(("0", "84")):
            return True
    return False


def spoken_numbers_to_digits(text: str) -> str:
    """Turn spoken Vietnamese numbers into digits where a time, count or date follows.

    "mười ba giờ" -> "13 giờ", "mười ba giờ rưỡi" -> "13:30 giờ", "hai người" -> "2 người".
    Only runs followed by gio/phut/nguoi/... (or minutes right after gio) change, so
    ordinary words such as "một chút" are left alone.
    """
    tokens = re.split(r"(\s+)", text)
    word_idx = [i for i, token in enumerate(tokens) if token and not token.isspace()]
    plain = {i: re.sub(r"[^\w]", "", unaccent(tokens[i])) for i in word_idx}
    out: list[tuple[int, int, str]] = []  # (first token index, last token index, replacement)
    position = 0
    while position < len(word_idx):
        start = position
        while position < len(word_idx) and plain[word_idx[position]] in _VI_NUMBER_WORDS:
            position += 1
        if position == start:
            position += 1
            continue
        run = [plain[word_idx[k]] for k in range(start, position)]
        nxt = plain[word_idx[position]] if position < len(word_idx) else ""
        prev = plain[word_idx[start - 1]] if start > 0 else ""
        value = _vi_number(run)
        if value is not None and ((nxt in _VI_COUNTED) or (prev == "gio" and run != ["khong"])):
            out.append((word_idx[start], word_idx[position - 1], str(value)))
    result = list(tokens)
    for first, last, digits in reversed(out):
        result[first:last + 1] = [digits]
    joined = "".join(result)
    # "13 giờ rưỡi" / "13 giờ 30" -> "13:30 giờ" so the clock parser reads the minutes.
    joined = re.sub(r"\b(\d{1,2})\s*(?:gi[oờ]|h)\s+r[uưỡ]+[oỡi]*i?\b", r"\1:30 giờ", joined, flags=re.IGNORECASE)
    joined = re.sub(r"\b(\d{1,2})\s+(?:giờ|gio|h)\s+(\d{1,2})\b(?!\s*(?:người|nguoi|khach|khách|phút|phut|p\b))",
                    r"\1:\2 giờ", joined, flags=re.IGNORECASE)
    return joined
