from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

from chatbot.conversation.booking_details import local_today, parse_date_expression
from chatbot.conversation.language import detect_language, unaccent
from chatbot.conversation.state import ConversationPhase, ConversationState, PendingAction
from chatbot.conversation.tool_orchestrator import ToolOrchestrator
from chatbot.gateway.client import HTTPClient
from chatbot.gateway.errors import ChatbotError, ChatbotErrorCode
from chatbot.models import (
    CheckPackageHoldEligibilityRequest,
    GetInvoiceRequest,
    GetLoyaltyRequest,
    GetPackageDetailRequest,
    ListCustomerPackagesRequest,
    ListInvoicesRequest,
    ListPackagePlansRequest,
    PreviewPackageScheduleRequest,
    SearchAvailableSlotsRequest,
    SearchCoursesRequest,
    SearchShopsRequest,
)
from chatbot.models.conversation import Conversation
from chatbot.models.intent import IntentType
from chatbot.tools.registry import ToolRegistry

VN_ZONE = ZoneInfo("Asia/Ho_Chi_Minh")
_WEEKDAYS_VI = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật"]
_ADDON_CMD_RE = re.compile(r"\badd-on\s+(add|remove)\s+(\d+)\b", re.IGNORECASE)
_ADDON_DONE_RE = re.compile(r"\badd-on\s+done\b|\b(?:khong chon them|bo qua|tiep tuc|skip)\b")
PHONE_RE = re.compile(r"(?<![\d+])(?:0\d{9,10}|\+84\d{9,10}|84\d{9,10}|\+[1-9]\d{8,14})(?!\d)")
INVOICE_REF_RE = re.compile(r"\b(?:HD\d{6,}|BK\d{6,}|PK\d{6,})\b", re.IGNORECASE)


def _fmt_vnd(amount: int | None) -> str:
    if amount is None:
        return "0đ"
    return f"{amount:,}đ".replace(",", ".")


def _fmt_vn_dt(iso_str: str | None) -> str:
    if not iso_str:
        return "N/A"
    try:
        raw = iso_str if re.search(r"(?:Z|[+-]\d{2}:?\d{2})$", iso_str) else f"{iso_str}Z"
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(VN_ZONE).strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return iso_str


def _is_affirmative(message: str) -> bool:
    plain = unaccent(message).strip()
    return plain in {"yes", "y", "ok", "okay", "confirm", "co", "xac nhan", "dong y", "duoc", "vang"}


def _is_negative(message: str) -> bool:
    plain = unaccent(message).strip()
    return plain in {"no", "n", "cancel", "khong", "huy", "thoi", "khong dong y"}


_CHANGE_TIME_RE = re.compile(
    r"\b(?:"
    r"(?:doi|thay doi|chon|chuyen|sua|cap nhat)\s+(?:lai\s+)?(?:gio|khung gio|thoi gian)(?:\s+khac)?"
    r"|(?:doi|chuyen)\s+sang(?:\s+gio|\s+luc)?\s*(?:[01]?\d|2[0-3]):[0-5]\d"
    r"|gio\s+khac"
    r"|change\s+(?:the\s+)?time|different\s+time|another\s+time|switch\s+to\s+(?:[01]?\d|2[0-3]):[0-5]\d"
    r")\b"
)
_CHANGE_DATE_RE = re.compile(
    r"\b(?:"
    r"(?:doi|thay doi|chon|chuyen|sua|cap nhat)\s+(?:lai\s+)?ngay(?:\s+khac|\s+bat dau)?"
    r"|ngay\s+khac|change\s+(?:the\s+)?date|different\s+date"
    r")\b"
)
_CHANGE_BRANCH_RE = re.compile(
    r"\b(?:"
    r"(?:doi|thay doi|chon|chuyen|sua|cap nhat)\s+(?:lai\s+)?chi nhanh(?:\s+khac)?"
    r"|chi nhanh\s+khac|change\s+(?:the\s+)?branch"
    r")\b"
)
_CHANGE_COURSE_RE = re.compile(
    r"\b(?:"
    r"(?:doi|thay doi|chon|chuyen|sua|cap nhat)\s+(?:lai\s+)?(?:lieu trinh|dich vu)(?:\s+khac)?"
    r"|change\s+(?:the\s+)?(?:treatment|service)"
    r")\b"
)
_CHANGE_PAYMENT_RE = re.compile(
    r"\b(?:"
    r"(?:doi|thay doi|chon|chuyen|sua|cap nhat)\s+(?:lai\s+)?(?:phuong thuc|thanh toan)"
    r"|change\s+(?:the\s+)?payment"
    r")\b"
)


def _is_change_time_request(message: str) -> bool:
    return bool(_CHANGE_TIME_RE.search(unaccent(message)))


def _is_change_date_request(message: str) -> bool:
    return bool(_CHANGE_DATE_RE.search(unaccent(message)))


def _is_change_branch_request(message: str) -> bool:
    return bool(_CHANGE_BRANCH_RE.search(unaccent(message)))


def _is_change_course_request(message: str) -> bool:
    return bool(_CHANGE_COURSE_RE.search(unaccent(message)))


def _is_change_payment_request(message: str) -> bool:
    return bool(_CHANGE_PAYMENT_RE.search(unaccent(message)))


def _schedule_validation_key(draft: dict[str, Any]) -> str:
    return "|".join([
        str(draft.get("planId") or ""),
        str(draft.get("shopId") or ""),
        str(draft.get("courseId") or ""),
        str(draft.get("startDate") or ""),
        str(draft.get("slotTime") or ""),
        str(draft.get("fixedWeekday") if draft.get("fixedWeekday") is not None else ""),
    ])


def _localize_schedule_reason(reason: str | None, locale: str) -> str:
    if not reason:
        return "khung giờ không khả dụng" if locale == "vi" else "time is unavailable"
    if locale != "vi":
        return reason
    mapping = {
        "Branch is closed at this time": "chi nhánh không mở cửa hoặc không đủ thời gian phục vụ trọn vẹn liệu trình vào khung giờ này",
        "Shop is not open for the requested time": "chi nhánh không mở cửa vào khung giờ này",
        "Date is in the past": "ngày đã qua",
        "Time is in the past": "giờ đã qua",
        "No qualified therapist available": "không có kỹ thuật viên phù hợp còn trống",
        "No bed available": "không còn giường trống",
        "Service is not available at this branch": "liệu trình không áp dụng tại chi nhánh này",
    }
    return mapping.get(reason, reason)


def _extract_phone(message: str) -> str | None:
    match = PHONE_RE.search(message)
    if not match:
        return None
    digits = re.sub(r"\D", "", match.group(0))
    if digits.startswith("84") and len(digits) in (11, 12):
        return "0" + digits[2:]
    return digits


def classify_self_service_intent(message: str) -> IntentType | None:
    plain = unaccent(message).strip()
    if not plain:
        return None

    if re.search(r"\b(?:tam dung|bao luu|hoan)\b.*\bgoi\b|\b(?:pause|hold|freeze)\b.*\bpackage\b", plain):
        return IntentType.PAUSE_PACKAGE

    if re.search(
        r"\b(?:goi dang su dung|goi cua toi|goi da mua|xem goi cua toi|kiem tra goi|"
        r"con bao nhieu buoi|my packages?|active packages?|view my packages?)\b",
        plain,
    ):
        return IntentType.VIEW_PACKAGES

    if re.search(
        r"\b(?:mua goi|dang ky goi|xem cac goi|cac goi massage|goi lieu trinh|bang gia goi|"
        r"buy (?:a )?package|purchase (?:a )?package|massage packages?|package plans?)\b",
        plain,
    ):
        return IntentType.PURCHASE_PACKAGE

    if re.search(
        r"\b(?:hoa don|xem hoa don|tra cuu hoa don|lich su thanh toan|"
        r"invoices?|receipts?)\b",
        plain,
    ):
        return IntentType.VIEW_INVOICES
    if INVOICE_REF_RE.search(message) and not re.search(
        r"\b(?:cancel|modify|change|reschedule|check|lookup|find|huy|doi|sua|kiem\s+tra|tra\s+cuu)\b.*\b(?:booking|appointment|reservation|lich)\b",
        plain,
    ):
        return IntentType.VIEW_INVOICES

    if re.search(
        r"\b(?:diem tich luy|diem thuong|hang thanh vien|diem cua toi|doi diem|"
        r"uu dai thanh vien|loyalty|my points|reward points|membership tier)\b",
        plain,
    ):
        return IntentType.VIEW_LOYALTY

    return None


def _payment_method_from_text(message: str) -> str | None:
    plain = unaccent(message)
    cb = re.search(r"\bpayment\s+method\s+(qr|cash)\b", plain)
    if cb:
        return cb.group(1)
    if re.search(r"\b(?:qr|chuyen khoan|transfer|bank|sepay)\b", plain):
        return "qr"
    if re.search(r"\b(?:tien mat|tai quay|cash|counter)\b", plain):
        return "cash"
    return None


def _match_shop_for_package(message: str, shops: list[Any]) -> Any | None:
    """Match a branch from a button callback ('shop id <id>') or Vietnamese/English text."""
    if not shops:
        return None
    words = re.findall(r"\w+", unaccent(message))
    reply = " ".join(words)
    if not reply:
        return None
    id_match = re.fullmatch(r"(?:shop|shop id|id) (\d+)", reply)
    if id_match or re.fullmatch(r"\d+", reply):
        sid = int(id_match.group(1) if id_match else reply)
        return next((s for s in shops if s.shopId == sid), None)

    # Exact or full-name substring match
    for s in shops:
        full = " ".join(re.findall(r"\w+", unaccent(s.shopName)))
        if full and re.search(rf"(?<!\w){re.escape(full)}(?!\w)", reply):
            return s

    # Suffix match (e.g., "Ben Thanh", "Thao Dien", "Phu Nhuan" for "An Nhien - Ben Thanh")
    suffix_matches = []
    for s in shops:
        name_words = re.findall(r"\w+", unaccent(s.shopName))
        for length in range(min(3, len(name_words)), 1, -1):
            suffix = " ".join(name_words[-length:])
            if re.search(rf"(?<!\w){re.escape(suffix)}(?!\w)", reply):
                suffix_matches.append(s)
                break
    if len(suffix_matches) == 1:
        return suffix_matches[0]

    # Single distinctive token fallback (e.g., "phu nhuan", "ben thanh")
    for s in shops:
        parts = [p.strip() for p in re.split(r"[-–—|]", unaccent(s.shopName)) if p.strip()]
        for part in reversed(parts):
            part_norm = " ".join(re.findall(r"\w+", part))
            if part_norm and re.search(rf"(?<!\w){re.escape(part_norm)}(?!\w)", reply):
                return s
    return None


def _format_plans_message(plans: list[Any], locale: str) -> str:
    if not plans:
        return (
            "Hiện tại chưa có gói massage nào đang mở bán."
            if locale == "vi"
            else "There are currently no active massage packages available."
        )
    return (
        "Dưới đây là các gói massage hiện có tại spa. Vui lòng bấm chọn gói bạn muốn đăng ký bên dưới:"
        if locale == "vi"
        else "Here are the available massage packages. Please select a package below:"
    )


def _format_packages_message(packages: list[Any], locale: str) -> str:
    if not packages:
        return (
            "Bạn chưa có gói massage nào trên hệ thống."
            if locale == "vi"
            else "You don't have any massage packages on file."
        )
    lines = ["Danh sách gói của bạn:" if locale == "vi" else "Your massage packages:"]
    for p in packages:
        lines.append(
            f"- **{p.planName}** (Mã: `{p.code}`) | Trạng thái: **{p.status}** | "
            f"Còn lại: {p.remainingDays}/{p.totalSessions} buổi | "
            f"Hiệu lực: {p.startDate} → {p.endDate} | "
            f"Vé thưởng còn: {p.bonusTicketsLeft} | Bảo lưu còn: {p.holdDaysLeft} ngày"
        )
        if p.bookings:
            recent_bookings = p.bookings[:5]
            history_str = "; ".join(
                f"{b.bookingDate} {b.startTime} ({b.status})" for b in recent_bookings
            )
            lines.append(f"  Lịch sử sử dụng gần đây: {history_str}")
    return "\n".join(lines)


def _format_invoice_detail(inv: Any) -> str:
    services_str = ", ".join(inv.services) if inv.services else inv.kind
    method_map = {"qr": "Chuyển khoản QR", "QR": "Chuyển khoản QR", "cash": "Tiền mặt tại quầy", "PAY_AT_COUNTER": "Thanh toán tại quầy", "package": "Gói dịch vụ"}
    status_map = {"paid": "Đã thanh toán", "pending": "Chờ thanh toán", "unpaid": "Chưa thanh toán", "refunded": "Đã hoàn tiền", "cancelled": "Đã hủy", "package": "Đã thanh toán theo gói"}
    method_label = method_map.get(inv.paymentMethod or "", inv.paymentMethod or "Chưa chọn")
    status_label = status_map.get(inv.paymentStatus or "", inv.paymentStatus or "N/A")
    return (
        f"- Hóa đơn **{inv.invoiceNumber}** (Mã tham chiếu: `{inv.referenceCode}`)\n"
        f"  Ngày: {_fmt_vn_dt(inv.date)} | Cơ sở: {inv.shopName or 'Spa'}\n"
        f"  Dịch vụ: {services_str}\n"
        f"  Số tiền: **{_fmt_vnd(inv.amount)}** | Phương thức: {method_label} | Trạng thái: **{status_label}**"
    )


def _format_loyalty_message(loy: Any) -> str:
    lines = [
        f"**Thông tin điểm tích lũy & hạng thành viên**",
        f"- Hạng hiện tại: **{loy.rank}** (Giảm giá thành viên: **{loy.discountPercent}%**, hệ số tích điểm: **x{loy.earnMultiplier}**)",
        f"- Điểm thưởng hiện có: **{loy.rewardPoints:,} điểm** (tương đương **{_fmt_vnd(loy.rewardPoints * loy.rewardPointValue)}**)",
        f"- Tổng điểm đã tích: **{loy.totalPointsEarned:,} điểm** | Tổng điểm đã đổi: **{loy.totalPointsRedeemed:,} điểm**",
        f"- Chi tiêu 12 tháng gần nhất: **{_fmt_vnd(loy.spendLast12Months)}** ({loy.tierPoints:,} điểm hạng)",
    ]
    if loy.expiringSoonPoints > 0:
        lines.append(f"- Lưu ý: Có **{loy.expiringSoonPoints:,} điểm** sắp hết hạn trong 30 ngày tới.")
    if loy.nextRank:
        lines.append(
            f"- Hạng tiếp theo: **{loy.nextRank.name}** (cần chi tiêu thêm **{_fmt_vnd(loy.nextRank.spendNeeded)}**)"
        )
    else:
        lines.append("- Bạn đang ở hạng thành viên cao nhất!")
    lines.append(
        f"\n**Quyền lợi & điều kiện đổi điểm:**\n"
        f"- 1 điểm = {_fmt_vnd(loy.rewardPointValue)}. Điểm có hiệu lực {loy.pointLifetimeDays} ngày kể từ ngày nhận.\n"
        f"- Có thể dùng điểm để giảm tối đa **{loy.maxRedeemPercent}%** giá trị hóa đơn sau ưu đãi hạng thành viên khi thanh toán dịch vụ."
    )
    if loy.recent:
        lines.append("\n**Lịch sử giao dịch điểm gần đây:**")
        kind_map = {
            "earn": "Tích điểm",
            "redeem": "Đổi điểm",
            "reverse_earn": "Hoàn tác điểm",
            "restore_redeem": "Hoàn lại điểm",
        }
        for entry in loy.recent[:5]:
            sign = "+" if entry.rewardPoints > 0 else ""
            lines.append(
                f"- {_fmt_vn_dt(entry.createdAt)}: {kind_map.get(entry.kind, entry.kind)} "
                f"**{sign}{entry.rewardPoints} điểm** ({entry.note or ''})"
            )
    return "\n".join(lines)


class SelfServiceHandler:
    """Handles customer self-service flows backed by Flask APIs."""

    def __init__(self, tool_registry: ToolRegistry, http_client: HTTPClient) -> None:
        self._registry = tool_registry
        self._http = http_client

    async def _ensure_verified(
        self,
        message: str,
        state: ConversationState,
        conversation: Conversation,
    ) -> tuple[str | None, str | None]:
        """Return (verified_phone, None) or (None, reply_message_to_user)."""
        phone = (
            _extract_phone(message)
            or state.self_service_phone
            or state.lookup_access_phone
            or state.lookup_phone
            or state.booking_context.phone_number
        )
        if not phone:
            msg = "Vui lòng cho tôi biết số điện thoại của bạn để xác minh thông tin."
            conversation.add_message("assistant", msg)
            return None, msg

        state.self_service_phone = phone
        if state.lookup_access_token and state.lookup_access_phone == phone:
            return phone, None

        # Need OTP challenge
        state.lookup_access_token = None
        state.lookup_access_phone = None
        try:
            challenge = await self._http.post(
                "/booking-access/challenges", json={"phoneNumber": phone}
            )
        except ChatbotError:
            msg = "Hiện không thể gửi mã xác minh. Vui lòng thử lại sau."
            conversation.add_message("assistant", msg)
            return None, msg

        state.lookup_pending_phone = phone
        delivery = (challenge.get("data") or {}).get("delivery")
        msg = (
            "Để bảo mật thông tin, vui lòng nhập mã xác minh 6 chữ số (trong môi trường dev, mã hiển thị ở terminal Flask API)."
            if delivery == "terminal"
            else f"Tôi đã gửi mã xác minh 6 chữ số tới số {phone}. Vui lòng nhập mã để tiếp tục."
        )
        conversation.add_message("assistant", msg)
        return None, msg

    def _clear_self_service(self, state: ConversationState) -> None:
        state.self_service_action = None
        state.self_service_invoice_ref = None
        state.package_purchase_draft = {}
        state.package_pause_draft = {}

    async def handle(
        self,
        intent: IntentType | None,
        message: str,
        state: ConversationState,
        conversation: Conversation,
    ) -> tuple[bool, str, dict[str, Any] | None] | None:
        """Handle a self-service turn. Returns (success, reply, data) or None if not self-service."""
        locale = detect_language(message)

        # 1. Handle pending write confirmation for purchasePackage or holdPackage
        if (
            state.phase == ConversationPhase.CONFIRMING_ACTION
            and state.pending_action
            and state.pending_action.tool_name in {"purchasePackage", "holdPackage"}
        ):
            return await self._handle_confirmation(message, state, conversation)

        # 2. Determine active self-service action
        action = None
        if intent in {
            IntentType.PURCHASE_PACKAGE,
            IntentType.VIEW_PACKAGES,
            IntentType.PAUSE_PACKAGE,
            IntentType.VIEW_INVOICES,
            IntentType.VIEW_LOYALTY,
        }:
            action = intent.value
            if state.self_service_action != action:
                self._clear_self_service(state)
                state.self_service_action = action  # type: ignore[assignment]
        elif state.self_service_action:
            action = state.self_service_action
        else:
            return None

        if action == "purchase_package":
            ok, msg = await self._handle_purchase_package(message, state, conversation, locale)
            return ok, msg, None
        if action == "view_packages":
            ok, msg = await self._handle_view_packages(message, state, conversation, locale)
            return ok, msg, None
        if action == "pause_package":
            ok, msg = await self._handle_pause_package(message, state, conversation)
            return ok, msg, None
        if action == "view_invoices":
            ok, msg = await self._handle_view_invoices(message, state, conversation)
            return ok, msg, None
        if action == "view_loyalty":
            ok, msg = await self._handle_view_loyalty(message, state, conversation)
            return ok, msg, None
        return None

    async def _handle_confirmation(
        self,
        message: str,
        state: ConversationState,
        conversation: Conversation,
    ) -> tuple[bool, str, dict[str, Any] | None]:
        assert state.pending_action is not None
        tool_name = state.pending_action.tool_name
        if state.pending_confirmation_expired():
            state.pending_action = None
            state.phase = ConversationPhase.GREETING
            self._clear_self_service(state)
            msg = "Yêu cầu xác nhận đã hết hạn. Vui lòng thực hiện lại thao tác."
            conversation.add_message("assistant", msg)
            return False, msg, None

        if _is_negative(message):
            state.pending_action = None
            state.phase = ConversationPhase.GREETING
            self._clear_self_service(state)
            msg = (
                "Đã hủy thao tác mua gói."
                if tool_name == "purchasePackage"
                else "Đã hủy yêu cầu tạm dừng gói."
            )
            conversation.add_message("assistant", msg)
            return True, msg, None

        if tool_name == "purchasePackage":
            plain = unaccent(message).strip()
            is_change = (
                _is_change_time_request(message)
                or _is_change_date_request(message)
                or _is_change_branch_request(message)
                or _is_change_course_request(message)
                or _is_change_payment_request(message)
                or plain in {"go back", "quay lai", "doi thong tin", "thay doi"}
                or bool(re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", message))
                or parse_date_expression(message) is not None
            )
            if is_change and not _is_affirmative(message):
                state.pending_action = None
                state.phase = ConversationPhase.GREETING
                forward_msg = "đổi giờ" if plain in {"go back", "quay lai", "doi thong tin", "thay doi"} else message
                ok, msg = await self._handle_purchase_package(
                    forward_msg, state, conversation, detect_language(message)
                )
                return ok, msg, None

        if not _is_affirmative(message):
            msg = "Vui lòng xác nhận ('Có' / 'Xác nhận') hoặc hủy ('Không' / 'Hủy') thao tác này."
            conversation.add_message("assistant", msg)
            return False, msg, None

        if state.pending_action.status != "pending":
            msg = "Yêu cầu này đang được xử lý hoặc đã hoàn tất."
            conversation.add_message("assistant", msg)
            return False, msg, None

        # Ensure the verified OTP token is present and matches the customer phone
        expected_phone = state.pending_action.arguments.get("phoneNumber") or state.self_service_phone
        if not state.lookup_access_token or (
            expected_phone and state.lookup_access_phone and state.lookup_access_phone != expected_phone
        ):
            state.pending_action = None
            state.phase = ConversationPhase.GREETING
            state.lookup_access_token = None
            state.lookup_access_phone = None
            if expected_phone:
                state.self_service_phone = expected_phone
                _, challenge_msg = await self._ensure_verified("", state, conversation)
                msg = (
                    "Phiên xác minh số điện thoại đã hết hạn trước khi xác nhận. "
                    + (challenge_msg or "Vui lòng nhập mã xác minh 6 chữ số mới để hoàn tất.")
                )
                conversation.history[-1][1] = msg
                return False, msg, None
            msg = "Phiên xác minh số điện thoại đã hết hạn. Vui lòng thực hiện lại."
            conversation.add_message("assistant", msg)
            return False, msg, None

        if tool_name == "purchasePackage":
            draft = state.package_purchase_draft
            # Revalidate schedule availability immediately before purchase creation
            if not draft.get("planId") or not draft.get("slotTime"):
                state.pending_action = None
                state.phase = ConversationPhase.GREETING
                msg = await self._prompt_time_selection(
                    draft, detect_language(message),
                    prefix_error="Thông tin khung giờ chưa được xác nhận hợp lệ.",
                )
                conversation.add_message("assistant", msg)
                return False, msg, None
            # Revalidate add-on compatibility and price against Flask before creating the purchase
            confirmed_total = draft.get("confirmedTotal")
            draft.pop("addOnOptionsKey", None)
            try:
                await self._ensure_addons(draft)
            except ChatbotError as err:
                state.pending_action = None
                state.phase = ConversationPhase.GREETING
                msg = f"Không thể kiểm tra dịch vụ bổ sung: {err.message}. Vui lòng thử lại."
                conversation.add_message("assistant", msg)
                return False, msg, None
            quote_err = await self._refresh_quote(draft, force=True)
            if quote_err or draft["quote"]["totalPrice"] != confirmed_total or (
                set(draft.get("addOnIds") or []) != set(state.pending_action.arguments.get("addOnIds") or [])
            ):
                state.pending_action = None
                state.phase = ConversationPhase.GREETING
                draft.pop("confirmedTotal", None)
                draft["addonsDecided"] = False if draft.get("addOnOptions") else True
                msg = (
                    "Giá hoặc dịch vụ thêm đã thay đổi so với lúc bạn chọn"
                    + (f" ({quote_err})" if quote_err else "")
                    + ". Vui lòng chọn lại dịch vụ thêm để cập nhật tổng tiền."
                )
                conversation.add_message("assistant", msg)
                return False, msg, None
            draft["addonsDecided"] = True
            draft["confirmedTotal"] = confirmed_total
            ok_sched, err_sched, clear_date = await self._validate_package_schedule(
                draft, detect_language(message), phone=expected_phone
            )
            if not ok_sched:
                state.pending_action = None
                state.phase = ConversationPhase.GREETING
                draft.pop("slotTime", None)
                draft.pop("validatedScheduleKey", None)
                if clear_date:
                    draft.pop("startDate", None)
                    draft.pop("availableTimes", None)
                    msg = self._date_prompt(draft, prefix_error=err_sched)
                else:
                    await self._fetch_available_times_for_package(draft)
                    msg = await self._prompt_time_selection(
                        draft, detect_language(message), prefix_error=err_sched
                    )
                conversation.add_message("assistant", msg)
                return False, msg, None

        shop_name_snapshot = state.package_purchase_draft.get("shopName")
        course_name_snapshot = state.package_purchase_draft.get("courseName")
        slot_time_snapshot = state.package_purchase_draft.get("slotTime")
        state.pending_action.arguments["accessToken"] = state.lookup_access_token
        orchestrator = ToolOrchestrator(self._registry)
        try:
            result = await orchestrator.execute_pending_action(state)
        except ChatbotError as err:
            state.pending_action = None
            state.phase = ConversationPhase.GREETING
            if err.code in {ChatbotErrorCode.UNAUTHORIZED, ChatbotErrorCode.FORBIDDEN}:
                state.lookup_access_token = None
                state.lookup_access_phone = None
                if expected_phone:
                    state.self_service_phone = expected_phone
                    _, challenge_msg = await self._ensure_verified("", state, conversation)
                    msg = (
                        "Phiên xác minh số điện thoại đã hết hạn. "
                        + (challenge_msg or "Vui lòng nhập lại mã xác minh 6 chữ số.")
                    )
                    conversation.history[-1][1] = msg
                    return False, msg, None
                msg = "Phiên xác minh số điện thoại đã hết hạn. Vui lòng thử lại."
            elif tool_name == "purchasePackage" and (
                err.code in {ChatbotErrorCode.BUSINESS_RULE_VIOLATION, ChatbotErrorCode.VALIDATION_ERROR}
                or any(k in err.message.lower() for k in ("schedule", "unavailable", "open", "closed", "slottime", "time"))
            ):
                draft = state.package_purchase_draft
                draft.pop("slotTime", None)
                draft.pop("validatedScheduleKey", None)
                await self._fetch_available_times_for_package(draft)
                msg = await self._prompt_time_selection(
                    draft, detect_language(message), prefix_error=err.message
                )
            else:
                msg = f"Không thể thực hiện yêu cầu: {err.message}"
            conversation.add_message("assistant", msg)
            return False, msg, None

        state.phase = ConversationPhase.ACTION_COMPLETE
        self._clear_self_service(state)
        if tool_name == "purchasePackage":
            code = result.get("code")
            plan_name = result.get("planName")
            price = _fmt_vnd(result.get("price"))
            method = result.get("paymentMethod")
            pkg_status = result.get("status") or "pending"
            invoice_url = result.get("invoiceUrl")
            payment_attempt = result.get("paymentAttempt") or {}
            bank = result.get("bank") or {}
            branch_line = f"- Chi nhánh: {shop_name_snapshot}" + (f" | Liệu trình: {course_name_snapshot}" if course_name_snapshot else "")
            schedule_line = f"- Hiệu lực dự kiến: {result.get('startDate')} → {result.get('endDate')}" + (f" (lúc {slot_time_snapshot})" if slot_time_snapshot else "")
            if method == "qr":
                msg = (
                    f"Đã tạo đơn đăng ký gói **{plan_name}**!\n"
                    f"- Mã gói: `{code}` | Tổng tiền: **{price}**\n"
                    f"{branch_line}\n"
                    f"{schedule_line}\n"
                    f"- Trạng thái: **Chờ thanh toán** (`{pkg_status}`)\n"
                    f"- Vui lòng bấm **Thanh toán ngay** bên dưới để mở trang thanh toán SePay QR (gói sẽ được kích hoạt sau khi hệ thống xác nhận chuyển khoản)."
                )
                response_data: dict[str, Any] = {
                    "kind": "package",
                    "packageId": result.get("packageId"),
                    "packageCode": code,
                    "status": "PENDING_PAYMENT",
                    "packageStatus": pkg_status,
                    "paymentMethod": method,
                    "totalAmount": result.get("price"),
                    "currency": "VND",
                    "invoiceUrl": invoice_url,
                    "payment": payment_attempt,
                    "bank": bank,
                    "phoneNumber": expected_phone,
                    "accessToken": state.lookup_access_token,
                }
            else:
                branch_target = shop_name_snapshot or "chi nhánh spa đã chọn"
                msg = (
                    f"Đã tạo đơn đăng ký gói **{plan_name}**!\n"
                    f"- Mã gói: `{code}` | Tổng tiền: **{price}**\n"
                    f"{branch_line}\n"
                    f"{schedule_line}\n"
                    f"- Phương thức: **Tiền mặt tại quầy** | Trạng thái: **Chờ thanh toán** (`{pkg_status}`)\n"
                    f"- Vui lòng đến thanh toán trực tiếp tại **{branch_target}** để kích hoạt gói."
                )
                response_data = {
                    "kind": "package",
                    "packageId": result.get("packageId"),
                    "packageCode": code,
                    "status": pkg_status,
                    "paymentMethod": method,
                }
            conversation.add_message("assistant", msg)
            return True, msg, response_data
        else:
            msg = (
                f"Đã tạm dừng gói `{result.get('code')}` thành công!\n"
                f"- Trạng thái: **{result.get('status')}** | Ngày hết hạn mới: **{result.get('endDate')}**\n"
                f"- Số ngày bảo lưu còn lại: **{result.get('holdDaysLeft')} ngày**"
            )
        conversation.add_message("assistant", msg)
        return True, msg, None

    async def _handle_view_packages(
        self,
        message: str,
        state: ConversationState,
        conversation: Conversation,
        locale: str,
    ) -> tuple[bool, str]:
        phone, challenge_msg = await self._ensure_verified(message, state, conversation)
        if not phone:
            return True, challenge_msg or ""

        try:
            list_tool = self._registry.get("listCustomerPackages")
            resp = await list_tool.execute(
                ListCustomerPackagesRequest(phoneNumber=phone, accessToken=state.lookup_access_token)
            )
            packages = resp.data
            if packages:
                detail_tool = self._registry.get("getPackageDetail")
                enriched = []
                for pkg in packages[:5]:
                    try:
                        det = await detail_tool.execute(
                            GetPackageDetailRequest(
                                packageId=pkg.packageId, accessToken=state.lookup_access_token
                            )
                        )
                        enriched.append(det.data)
                    except ChatbotError:
                        enriched.append(pkg)
                packages = enriched
        except ChatbotError as err:
            if err.code in {ChatbotErrorCode.UNAUTHORIZED, ChatbotErrorCode.FORBIDDEN}:
                state.lookup_access_token = None
                return await self._handle_view_packages(message, state, conversation, locale)
            msg = f"Không thể tải danh sách gói hiện tại: {err.message}"
            conversation.add_message("assistant", msg)
            return False, msg

        self._clear_self_service(state)
        msg = _format_packages_message(packages, locale)
        conversation.add_message("assistant", msg)
        return True, msg

    async def _handle_view_invoices(
        self,
        message: str,
        state: ConversationState,
        conversation: Conversation,
    ) -> tuple[bool, str]:
        ref_match = INVOICE_REF_RE.search(message)
        if ref_match:
            state.self_service_invoice_ref = ref_match.group(0).upper()

        phone, challenge_msg = await self._ensure_verified(message, state, conversation)
        if not phone:
            return True, challenge_msg or ""

        try:
            if state.self_service_invoice_ref:
                tool = self._registry.get("getInvoice")
                resp = await tool.execute(
                    GetInvoiceRequest(
                        phoneNumber=phone,
                        invoiceRef=state.self_service_invoice_ref,
                        accessToken=state.lookup_access_token,
                    )
                )
                msg = "**Chi tiết hóa đơn:**\n" + _format_invoice_detail(resp.data)
                self._clear_self_service(state)
            else:
                tool = self._registry.get("listInvoices")
                resp = await tool.execute(
                    ListInvoicesRequest(phoneNumber=phone, accessToken=state.lookup_access_token)
                )
                if not resp.data:
                    msg = "Bạn chưa có hóa đơn nào trên hệ thống."
                    self._clear_self_service(state)
                else:
                    lines = ["**Danh sách hóa đơn của bạn:**"]
                    for inv in resp.data[:10]:
                        lines.append(_format_invoice_detail(inv))
                    lines.append("\nBạn có thể nhập mã hóa đơn (ví dụ `HD...` hoặc `BK...`) để xem riêng hóa đơn đó.")
                    msg = "\n".join(lines)
        except ChatbotError as err:
            if err.code in {ChatbotErrorCode.UNAUTHORIZED, ChatbotErrorCode.FORBIDDEN}:
                state.lookup_access_token = None
                return await self._handle_view_invoices(message, state, conversation)
            if err.code == ChatbotErrorCode.NOT_FOUND:
                msg = f"Không tìm thấy hóa đơn `{state.self_service_invoice_ref}` thuộc số điện thoại của bạn."
                state.self_service_invoice_ref = None
                conversation.add_message("assistant", msg)
                return False, msg
            msg = f"Không thể tra cứu hóa đơn lúc này: {err.message}"
            conversation.add_message("assistant", msg)
            return False, msg

        conversation.add_message("assistant", msg)
        return True, msg

    async def _handle_view_loyalty(
        self,
        message: str,
        state: ConversationState,
        conversation: Conversation,
    ) -> tuple[bool, str]:
        phone, challenge_msg = await self._ensure_verified(message, state, conversation)
        if not phone:
            return True, challenge_msg or ""

        try:
            tool = self._registry.get("getLoyalty")
            resp = await tool.execute(
                GetLoyaltyRequest(phoneNumber=phone, accessToken=state.lookup_access_token)
            )
        except ChatbotError as err:
            if err.code in {ChatbotErrorCode.UNAUTHORIZED, ChatbotErrorCode.FORBIDDEN}:
                state.lookup_access_token = None
                return await self._handle_view_loyalty(message, state, conversation)
            msg = f"Không thể tải thông tin điểm tích lũy lúc này: {err.message}"
            conversation.add_message("assistant", msg)
            return False, msg

        self._clear_self_service(state)
        msg = _format_loyalty_message(resp.data)
        conversation.add_message("assistant", msg)
        return True, msg

    async def _handle_pause_package(
        self,
        message: str,
        state: ConversationState,
        conversation: Conversation,
    ) -> tuple[bool, str]:
        draft = state.package_pause_draft
        # Extract date and days from current message before potential OTP pause
        parsed_date = parse_date_expression(message)
        if parsed_date:
            draft["fromDate"] = parsed_date["date"]
        days_match = re.search(r"\b(\d{1,2})\s*(?:ngay|days?)\b", unaccent(message))
        if days_match:
            draft["days"] = int(days_match.group(1))
        code_match = re.search(r"\bPK\d{6,}\b", message.upper())
        if code_match:
            draft["code"] = code_match.group(0)

        phone, challenge_msg = await self._ensure_verified(message, state, conversation)
        if not phone:
            return True, challenge_msg or ""

        try:
            list_tool = self._registry.get("listCustomerPackages")
            pkgs_resp = await list_tool.execute(
                ListCustomerPackagesRequest(phoneNumber=phone, accessToken=state.lookup_access_token)
            )
            packages = pkgs_resp.data
        except ChatbotError as err:
            if err.code in {ChatbotErrorCode.UNAUTHORIZED, ChatbotErrorCode.FORBIDDEN}:
                state.lookup_access_token = None
                return await self._handle_pause_package(message, state, conversation)
            msg = f"Không thể kiểm tra danh sách gói: {err.message}"
            conversation.add_message("assistant", msg)
            return False, msg

        if not packages:
            self._clear_self_service(state)
            msg = "Bạn chưa có gói nào để tạm dừng."
            conversation.add_message("assistant", msg)
            return False, msg

        selected = None
        if draft.get("packageId"):
            selected = next((p for p in packages if p.packageId == draft["packageId"]), None)
        if selected is None and draft.get("code"):
            selected = next((p for p in packages if p.code.upper() == draft["code"].upper()), None)
        if selected is None:
            active_pkgs = [p for p in packages if p.status == "active"]
            if len(active_pkgs) == 1:
                selected = active_pkgs[0]
            elif len(packages) == 1:
                selected = packages[0]
            elif active_pkgs:
                lines = ["Bạn muốn tạm dừng gói nào? Vui lòng chọn mã gói:"]
                for p in active_pkgs:
                    lines.append(f"- `{p.code}`: {p.planName} (Bảo lưu còn {p.holdDaysLeft} ngày)")
                msg = "\n".join(lines)
                conversation.add_message("assistant", msg)
                return True, msg
            else:
                selected = packages[0]

        draft["packageId"] = selected.packageId
        draft["code"] = selected.code
        draft["planName"] = selected.planName

        elig_tool = self._registry.get("checkPackageHoldEligibility")
        try:
            elig = await elig_tool.execute(
                CheckPackageHoldEligibilityRequest(
                    packageId=selected.packageId,
                    fromDate=draft.get("fromDate"),
                    days=draft.get("days"),
                    accessToken=state.lookup_access_token,
                )
            )
        except ChatbotError as err:
            msg = f"Không thể kiểm tra điều kiện tạm dừng gói: {err.message}"
            conversation.add_message("assistant", msg)
            return False, msg

        info = elig.data
        if not info.eligible:
            # Clear invalid date/days so user can enter new ones if it's a parameter error
            if info.errorCode == "VALIDATION_ERROR" or info.errorCode == "HOLD_TOO_LATE":
                draft.pop("fromDate", None)
                draft.pop("days", None)
            else:
                self._clear_self_service(state)
            msg = (
                f"Gói `{info.code}` hiện **không đủ điều kiện tạm dừng**: {info.reason}.\n"
                f"(Số ngày bảo lưu đã dùng: {info.holdDaysUsed}/{info.maxHoldDays} ngày, còn lại: {info.holdDaysLeft} ngày)."
            )
            conversation.add_message("assistant", msg)
            return False, msg

        if not draft.get("fromDate") or not draft.get("days"):
            msg = (
                f"Gói **{info.planName}** (`{info.code}`) đủ điều kiện tạm dừng.\n"
                f"- Điều kiện: Tối đa {info.maxHoldDays} ngày (bạn còn **{info.holdDaysLeft} ngày**), "
                f"ngày bắt đầu phải từ **{info.minStartDate}** trở đi, và không áp dụng cho buổi đặt trong vòng {info.freeCancelWindowHours} giờ tới.\n"
                f"Vui lòng cho biết **ngày bắt đầu tạm dừng** và **số ngày muốn tạm dừng** (ví dụ: 'từ ngày mai 5 ngày')."
            )
            conversation.add_message("assistant", msg)
            return True, msg

        # Both fromDate & days provided and Flask confirmed eligible -> require explicit confirmation
        state.pending_action = PendingAction(
            tool_name="holdPackage",
            arguments={
                "packageId": info.packageId,
                "fromDate": draft["fromDate"],
                "days": draft["days"],
                "accessToken": state.lookup_access_token,
            },
        )
        state.phase = ConversationPhase.CONFIRMING_ACTION
        msg = (
            f"Vui lòng xác nhận yêu cầu **tạm dừng gói {info.planName}** (`{info.code}`):\n"
            f"- Bắt đầu từ: **{draft['fromDate']}** trong **{draft['days']} ngày**\n"
            f"- Điều kiện: Thời hạn gói sẽ tự động gia hạn thêm {draft['days']} ngày; "
            f"số ngày bảo lưu còn lại sau khi tạm dừng là **{info.holdDaysLeft - draft['days']} ngày**.\n"
            f"Bạn xác nhận thực hiện chứ? (Trả lời 'Có' để xác nhận hoặc 'Không' để hủy)"
        )
        conversation.add_message("assistant", msg)
        return True, msg

    async def _fetch_available_times_for_package(self, draft: dict[str, Any]) -> list[str]:
        """Fetch available time slots from Flask for the selected branch, treatment, and start date."""
        shop_id = draft.get("shopId")
        course_id = draft.get("courseId")
        start_date_str = draft.get("startDate")
        if not shop_id or not course_id or not start_date_str:
            draft.pop("availableTimes", None)
            return []
        try:
            start_day = date.fromisoformat(start_date_str)
        except (TypeError, ValueError):
            draft.pop("availableTimes", None)
            return []
        duration = int(draft.get("serviceDuration") or 60)
        try:
            if self._registry.has("searchAvailableSlots"):
                resp = await self._registry.get("searchAvailableSlots").execute(
                    SearchAvailableSlotsRequest(
                        shopId=int(shop_id),
                        date=start_day,
                        duration=duration,
                        numberOfPeople=1,
                        courseIds=str(course_id),
                    )
                )
                slots = resp.data if resp.success else []
                times = sorted({
                    s.startTime.strftime("%H:%M")
                    for s in slots
                    if s.availableCapacity >= 1
                })
            else:
                raw = await self._http.get(
                    f"/shops/{int(shop_id)}/available-slots",
                    params={
                        "date": start_day.isoformat(),
                        "duration": duration,
                        "numberOfPeople": 1,
                        "courseIds": str(course_id),
                    },
                )
                raw_slots = raw.get("data") or [] if raw.get("success") else []
                times = sorted({
                    str(s.get("startTime") or "")[:5]
                    for s in raw_slots
                    if (s.get("availableCapacity") or 0) >= 1 and s.get("startTime")
                })
        except ChatbotError:
            times = []
        if times:
            draft["availableTimes"] = times
        else:
            draft.pop("availableTimes", None)
        return times

    async def _validate_package_schedule(
        self,
        draft: dict[str, Any],
        locale: str,
        phone: str | None = None,
    ) -> tuple[bool, str | None, bool]:
        """Validate package schedule against Flask preview endpoint.

        Returns (is_valid, error_message, should_clear_start_date).
        """
        plan_id = draft.get("planId")
        start_date_str = draft.get("startDate")
        slot_time = draft.get("slotTime")
        if not plan_id or not start_date_str or not slot_time:
            return False, "Thiếu thông tin ngày bắt đầu hoặc khung giờ.", False
        try:
            if self._registry.has("previewPackageSchedule"):
                resp = await self._registry.get("previewPackageSchedule").execute(
                    PreviewPackageScheduleRequest(
                        planId=int(plan_id),
                        startDate=start_date_str,
                        shopId=draft.get("shopId"),
                        courseId=draft.get("courseId"),
                        slotTime=slot_time,
                        weekday=draft.get("fixedWeekday"),
                        phone=phone,
                    )
                )
                preview = resp.data
                all_available = preview.allAvailable
                unavailable = preview.unavailableDates
                service_duration = preview.serviceDuration
            else:
                params: dict[str, str | int] = {"startDate": start_date_str, "slotTime": slot_time}
                if draft.get("shopId") is not None:
                    params["shopId"] = int(draft["shopId"])
                if draft.get("courseId") is not None:
                    params["courseId"] = int(draft["courseId"])
                if draft.get("fixedWeekday") is not None:
                    params["weekday"] = int(draft["fixedWeekday"])
                if phone:
                    params["phone"] = phone
                raw = await self._http.get(f"/packages/plans/{int(plan_id)}/preview", params=params)
                pdata = raw.get("data") or {}
                all_available = bool(pdata.get("allAvailable"))
                unavailable = pdata.get("unavailableDates") or []
                service_duration = int(pdata.get("serviceDuration") or 60)
        except ChatbotError as err:
            err_lower = err.message.lower()
            clear_date = any(k in err_lower for k in ("startdate", "weekday", "date is in the past", "date cannot be in the past"))
            return False, err.message, clear_date

        draft["serviceDuration"] = service_duration
        if all_available:
            draft["validatedScheduleKey"] = _schedule_validation_key(draft)
            draft.pop("availableTimes", None)
            return True, None, False

        first = unavailable[0] if unavailable else {}
        bad_date = first.get("date") or start_date_str
        bad_reason = _localize_schedule_reason(first.get("reason"), locale)
        if locale == "en":
            msg = f"The time **{slot_time}** on **{bad_date}** is unavailable ({bad_reason})."
        else:
            msg = f"Khung giờ **{slot_time}** ngày **{bad_date}** không khả dụng ({bad_reason})."
        clear_date = first.get("reason") == "Date is in the past"
        return False, msg, clear_date

    async def _prompt_time_selection(
        self,
        draft: dict[str, Any],
        locale: str,
        *,
        prefix_error: str | None = None,
    ) -> str:
        """Build a prompt asking the customer to pick an available time (with buttons when available)."""
        times = draft.get("availableTimes") or []
        branch_name = draft.get("shopName") or "chi nhánh đã chọn"
        start_date_str = draft.get("startDate") or ""
        if times:
            if locale == "en":
                prompt = (
                    f"Please select an available time for **{start_date_str}** at **{branch_name}** below "
                    f"(or enter another time like 10:00)."
                )
            else:
                prompt = (
                    f"Vui lòng chọn khung giờ khác cho ngày **{start_date_str}** tại **{branch_name}** bên dưới "
                    f"(hoặc nhập giờ mong muốn, ví dụ: 10:00)."
                )
        else:
            if locale == "en":
                prompt = (
                    f"No available time slots were found on **{start_date_str}** at **{branch_name}**. "
                    f"Please pick another start date or time."
                )
            else:
                prompt = (
                    f"Hiện không có khung giờ trống phù hợp vào ngày **{start_date_str}** tại **{branch_name}**. "
                    f"Vui lòng chọn ngày bắt đầu khác (nút \"Chọn ngày khác\") hoặc nhập giờ khác."
                )
        return f"{prefix_error}\n{prompt}" if prefix_error else prompt

    # ------------------------------------------------------------------ add-ons / quote / start date
    @staticmethod
    def _reset_addons(draft: dict[str, Any], *, keep_ids: bool = False) -> None:
        """Drop add-on options/decision so they are re-fetched from Flask for the current branch + treatment."""
        for key in ("addOnOptions", "addOnOptionsKey", "addonsDecided", "quote", "quoteKey", "confirmedTotal"):
            draft.pop(key, None)
        if not keep_ids:
            draft.pop("addOnIds", None)

    @staticmethod
    def _remember_shop(draft: dict[str, Any], shop: Any) -> None:
        draft["shopId"] = shop.shopId
        draft["shopName"] = shop.shopName
        close = getattr(shop, "closeTime", None)
        if close is not None:
            draft["shopCloseTime"] = close.strftime("%H:%M")

    async def _ensure_addons(self, draft: dict[str, Any]) -> list[dict[str, Any]]:
        """Fetch add-ons Flask says are compatible with this plan/branch/treatment; prune incompatible picks."""
        key = [draft.get("planId"), draft.get("shopId"), draft.get("courseId")]
        if draft.get("addOnOptionsKey") == key:
            return draft.get("addOnOptions") or []
        raw = await self._http.get(
            f"/packages/plans/{int(draft['planId'])}/addons",
            params={"shopId": int(draft["shopId"]), "courseId": int(draft["courseId"])},
        )
        options = [
            {
                "courseId": int(a["courseId"]), "courseName": a["courseName"],
                "duration": int(a["duration"]), "price": int(a["price"]),
            }
            for a in (raw.get("data") or [])
        ]
        valid_ids = {a["courseId"] for a in options}
        previous = list(draft.get("addOnIds") or [])
        draft["addOnIds"] = [i for i in previous if i in valid_ids]
        draft["addOnOptions"] = options
        draft["addOnOptionsKey"] = key
        draft.pop("quote", None)
        draft.pop("quoteKey", None)
        draft.pop("confirmedTotal", None)
        draft["addonsDecided"] = False if options else True
        return options

    async def _refresh_quote(self, draft: dict[str, Any], *, force: bool = False) -> str | None:
        """Ask Flask for the package price. Returns an error message, or None when draft['quote'] is current."""
        ids = sorted(draft.get("addOnIds") or [])
        key = [draft.get("planId"), draft.get("shopId"), draft.get("courseId"), ids]
        if not force and draft.get("quoteKey") == key and draft.get("quote"):
            return None
        try:
            raw = await self._http.get(
                f"/packages/plans/{int(draft['planId'])}/quote",
                params={
                    "shopId": int(draft["shopId"]), "courseId": int(draft["courseId"]),
                    "addOnIds": ",".join(str(i) for i in ids),
                },
            )
        except ChatbotError as err:
            return err.message
        quote = raw.get("data") or {}
        if "totalPrice" not in quote:
            return "Không thể tính giá gói lúc này."
        draft["quote"] = quote
        draft["quoteKey"] = key
        draft["price"] = quote.get("basePrice", draft.get("price"))
        return None

    @staticmethod
    def _purchase_summary(draft: dict[str, Any]) -> str:
        quote = draft["quote"]
        method_label = "Chuyển khoản QR" if draft["method"] == "qr" else "Tiền mặt tại quầy"
        start_day = date.fromisoformat(draft["startDate"])
        weekday_idx = draft["fixedWeekday"] if draft.get("fixedWeekday") is not None else start_day.weekday()
        schedule_label = (
            f"{_WEEKDAYS_VI[weekday_idx]} hàng tuần lúc {draft['slotTime']}"
            if draft.get("packageType") == "weekly" else f"Hằng ngày lúc {draft['slotTime']}"
        )
        addon_lines = "".join(
            f"  • {a['courseName']} ({a['duration']} phút) — {_fmt_vnd(a['price'])}\n"
            for a in quote["addOns"]
        ) or "  • Không chọn\n"
        return (
            "Thông tin mua gói:\n"
            f"- Gói: **{draft['planName']}** — giá gói **{_fmt_vnd(quote['basePrice'])}**\n"
            f"- Chi nhánh: {draft.get('shopName')}\n"
            f"- Liệu trình (đã bao gồm trong gói): {draft.get('courseName')}\n"
            f"- Dịch vụ thêm (tính phí):\n{addon_lines}"
            f"- Bắt đầu từ: **{draft['startDate']}**\n"
            f"- Lịch gói: {schedule_label}\n"
            f"- Phương thức thanh toán: **{method_label}**\n"
            f"- Tổng thanh toán: **{_fmt_vnd(quote['totalPrice'])}**"
            f" (gói {_fmt_vnd(quote['basePrice'])} + dịch vụ thêm {_fmt_vnd(quote['addOnTotal'])})"
        )

    @staticmethod
    def _addon_prompt(draft: dict[str, Any]) -> str:
        selected = set(draft.get("addOnIds") or [])
        lines = [
            f"Liệu trình **{draft.get('courseName')}** đã được **bao gồm trong gói** "
            f"**{draft['planName']}** ({_fmt_vnd(draft['price'])}).",
            "Bạn có muốn thêm dịch vụ bổ sung (**tính phí riêng**) không? Có thể chọn nhiều dịch vụ hoặc bỏ qua:",
        ]
        for a in draft.get("addOnOptions") or []:
            mark = "✅" if a["courseId"] in selected else "➕"
            lines.append(f"- {mark} {a['courseName']} — {a['duration']} phút — {_fmt_vnd(a['price'])}")
        if selected:
            lines.append("Bấm 'Tiếp tục' khi đã chọn xong; tổng tiền sẽ được Flask tính trước khi xác minh.")
        return "\n".join(lines)

    @staticmethod
    def _date_prompt(draft: dict[str, Any], prefix_error: str | None = None) -> str:
        weekday = draft.get("fixedWeekday")
        rule = f" Gói này chỉ áp dụng vào **{_WEEKDAYS_VI[weekday]}**." if weekday is not None else ""
        prompt = (
            f"Vui lòng chọn ngày bắt đầu gói **{draft['planName']}** tại **{draft.get('shopName')}** bằng các nút bên dưới "
            f"hoặc bấm **Chọn ngày khác**.{rule}"
        )
        return f"{prefix_error}\n{prompt}" if prefix_error else prompt

    @staticmethod
    def _start_date_error(draft: dict[str, Any], iso_date: str) -> str | None:
        """Cheap plan-rule checks (Asia/Ho_Chi_Minh). Branch hours/capacity are enforced by Flask afterwards."""
        try:
            day = date.fromisoformat(iso_date)
        except (TypeError, ValueError):
            return "Ngày bắt đầu không hợp lệ."
        if day < local_today():
            return f"Ngày **{iso_date}** đã qua, không thể bắt đầu gói vào ngày này."
        weekday = draft.get("fixedWeekday")
        if weekday is not None and day.weekday() != weekday:
            return f"Ngày **{iso_date}** không phải **{_WEEKDAYS_VI[weekday]}** — ngày cố định của gói này."
        return None

    async def _handle_purchase_package(
        self,
        message: str,
        state: ConversationState,
        conversation: Conversation,
        locale: str,
    ) -> tuple[bool, str]:
        draft = state.package_purchase_draft

        # Load plans if not yet cached
        if "plans" not in draft:
            try:
                plans_resp = await self._registry.get("listPackagePlans").execute(ListPackagePlansRequest())
                draft["plans"] = [p.model_dump() for p in plans_resp.data]
            except ChatbotError as err:
                msg = f"Không thể tải danh sách gói massage lúc này: {err.message}"
                conversation.add_message("assistant", msg)
                return False, msg

        plans_data: list[dict[str, Any]] = draft.get("plans", [])

        # Try matching plan from message (button callback 'package id <id>' or text fallback)
        if not draft.get("planId"):
            plain = unaccent(message)
            chosen = None
            pkg_id_match = re.search(r"\bpackage\s+id\s+(\d+)\b", plain)
            if pkg_id_match:
                pid = int(pkg_id_match.group(1))
                chosen = next((p for p in plans_data if p["planId"] == pid), None)
            if chosen is None:
                num_match = re.fullmatch(r"\s*(\d+)\s*", plain)
                if num_match:
                    idx = int(num_match.group(1)) - 1
                    if 0 <= idx < len(plans_data):
                        chosen = plans_data[idx]
            if chosen is None:
                for p in plans_data:
                    if unaccent(p["name"]) in plain or (f"{p['days']} ngay" in plain and p["packageType"] == "daily"):
                        chosen = p
                        break
            if chosen is None:
                from chatbot.models import PackagePlanInfo
                plan_objs = [PackagePlanInfo(**p) for p in plans_data]
                msg = _format_plans_message(plan_objs, locale)
                conversation.add_message("assistant", msg)
                return True, msg

            draft["planId"] = chosen["planId"]
            draft["planName"] = chosen["name"]
            draft["packageType"] = chosen.get("packageType", "daily")
            draft["price"] = chosen["price"]
            draft["serviceDuration"] = chosen.get("serviceDuration") or 60
            if chosen.get("shopId"):
                draft["shopId"] = chosen["shopId"]
                draft["shopName"] = chosen.get("shopName")
            if chosen.get("courseId"):
                draft["courseId"] = chosen["courseId"]
                draft["courseName"] = chosen.get("courseName")
            if chosen.get("fixedTime"):
                draft["slotTime"] = chosen["fixedTime"]
            if chosen.get("fixedWeekday") is not None:
                draft["fixedWeekday"] = chosen["fixedWeekday"]

        # Handle explicit change requests while preserving other selected package details
        time_match = re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", message)
        parsed_date = parse_date_expression(message)
        method = _payment_method_from_text(message)

        if _is_change_branch_request(message):
            state.lookup_pending_phone = None
            draft.pop("shopId", None)
            draft.pop("shopName", None)
            draft.pop("courseId", None)
            draft.pop("courseName", None)
            draft.pop("shopCloseTime", None)
            self._reset_addons(draft)
            draft.pop("validatedScheduleKey", None)
            draft.pop("availableTimes", None)
        if _is_change_course_request(message):
            state.lookup_pending_phone = None
            draft.pop("courseId", None)
            draft.pop("courseName", None)
            # keep picks so compatible add-ons survive; incompatible ones are pruned on refetch
            self._reset_addons(draft, keep_ids=True)
            draft.pop("addOnOptionsKey", None)
            draft.pop("validatedScheduleKey", None)
            draft.pop("availableTimes", None)
        if _is_change_date_request(message) and not parsed_date:
            state.lookup_pending_phone = None
            draft.pop("startDate", None)
            draft.pop("validatedScheduleKey", None)
            draft.pop("availableTimes", None)
        if _is_change_payment_request(message) and not method:
            draft.pop("method", None)
        if _is_change_time_request(message) and not time_match:
            state.lookup_pending_phone = None
            draft.pop("slotTime", None)
            draft.pop("validatedScheduleKey", None)
            if draft.get("shopId") and draft.get("courseId") and draft.get("startDate"):
                await self._fetch_available_times_for_package(draft)
                msg = await self._prompt_time_selection(draft, locale)
                conversation.add_message("assistant", msg)
                return True, msg

        # Extract startDate, slotTime, payment method from message
        date_error: str | None = None
        if parsed_date and parsed_date["date"] != draft.get("startDate"):
            date_error = self._start_date_error(draft, parsed_date["date"])
            if date_error is None:
                draft["startDate"] = parsed_date["date"]
                draft.pop("validatedScheduleKey", None)
                draft.pop("availableTimes", None)
        if time_match:
            new_slot_time = f"{int(time_match.group(1)):02d}:{time_match.group(2)}"
            if new_slot_time != draft.get("slotTime"):
                draft["slotTime"] = new_slot_time
                draft.pop("validatedScheduleKey", None)
        if method:
            draft["method"] = method

        # Resolve shopId if missing
        if not draft.get("shopId"):
            try:
                shops_resp = await self._registry.get("searchShops").execute(SearchShopsRequest())
            except ChatbotError as err:
                msg = f"Không thể tải chi nhánh: {err.message}. Vui lòng thử lại."
                conversation.add_message("assistant", msg)
                return False, msg
            shops = [s for s in shops_resp.data if (s.status or "").casefold() not in {"closed", "inactive"}]
            matched_shop = _match_shop_for_package(message, shops)
            if matched_shop:
                self._remember_shop(draft, matched_shop)
                draft.pop("shops", None)
                draft.pop("validatedScheduleKey", None)
            elif len(shops) == 1:
                self._remember_shop(draft, shops[0])
                draft.pop("shops", None)
                draft.pop("validatedScheduleKey", None)
            else:
                draft["shops"] = [s.model_dump(mode="json") for s in shops]
                msg = f"Bạn đã chọn **{draft['planName']}**. Vui lòng chọn chi nhánh áp dụng gói bên dưới:"
                conversation.add_message("assistant", msg)
                return True, msg

        # Resolve courseId if missing
        if not draft.get("courseId"):
            try:
                courses_resp = await self._registry.get("searchCourses").execute(
                    SearchCoursesRequest(shopId=draft["shopId"], type="main")
                )
            except ChatbotError as err:
                msg = f"Đã lưu chi nhánh **{draft.get('shopName')}**, nhưng chưa tải được liệu trình: {err.message}. Vui lòng thử lại."
                conversation.add_message("assistant", msg)
                return False, msg
            courses = [
                c for c in courses_resp.data
                if any(d.duration == 60 for d in c.durations) or c.duration == 60
            ] or courses_resp.data
            plain = unaccent(message)
            cid_match = re.search(r"\bcourse\s+id\s+(\d+)\b", plain)
            matched_course = None
            if cid_match:
                cid = int(cid_match.group(1))
                matched_course = next((c for c in courses if c.courseId == cid), None)
            if matched_course is None:
                matched_course = next((c for c in courses if unaccent(c.courseName) in plain), None)
            if matched_course:
                draft["courseId"] = matched_course.courseId
                draft["courseName"] = matched_course.courseName
                draft.pop("courses", None)
                draft.pop("validatedScheduleKey", None)
            elif len(courses) == 1:
                draft["courseId"] = courses[0].courseId
                draft["courseName"] = courses[0].courseName
                draft.pop("courses", None)
                draft.pop("validatedScheduleKey", None)
            else:
                draft["courses"] = [c.model_dump(mode="json") for c in courses]
                msg = (
                    f"Chi nhánh **{draft.get('shopName')}** đã được chọn. "
                    f"Vui lòng bấm chọn liệu trình cho gói **{draft['planName']}** bên dưới:"
                )
                conversation.add_message("assistant", msg)
                return True, msg

        # Add-ons: only those Flask lists as compatible with this plan + branch + treatment
        try:
            options = await self._ensure_addons(draft)
        except ChatbotError as err:
            msg = f"Không thể tải dịch vụ bổ sung: {err.message}. Vui lòng thử lại."
            conversation.add_message("assistant", msg)
            return False, msg
        if not draft.get("addonsDecided"):
            cmd = _ADDON_CMD_RE.search(message)
            if cmd:
                addon_id = int(cmd.group(2))
                ids = list(draft.get("addOnIds") or [])
                if not any(a["courseId"] == addon_id for a in options):
                    msg = "Dịch vụ bổ sung này không áp dụng cho gói/liệu trình đã chọn.\n" + self._addon_prompt(draft)
                    conversation.add_message("assistant", msg)
                    return True, msg
                if cmd.group(1).lower() == "add" and addon_id not in ids:
                    ids.append(addon_id)
                elif cmd.group(1).lower() == "remove":
                    ids = [i for i in ids if i != addon_id]
                draft["addOnIds"] = ids
                draft.pop("quote", None)
            elif _ADDON_DONE_RE.search(unaccent(message)):
                draft["addonsDecided"] = True
            if not draft.get("addonsDecided"):
                msg = self._addon_prompt(draft)
                conversation.add_message("assistant", msg)
                return True, msg
        quote_err = await self._refresh_quote(draft)
        if quote_err:
            self._reset_addons(draft)
            msg = f"Không thể tính giá gói: {quote_err}"
            conversation.add_message("assistant", msg)
            return True, msg

        if not draft.get("startDate"):
            msg = self._date_prompt(draft, prefix_error=date_error)
            conversation.add_message("assistant", msg)
            return True, msg
        if not draft.get("slotTime"):
            await self._fetch_available_times_for_package(draft)
            msg = await self._prompt_time_selection(draft, locale)
            conversation.add_message("assistant", msg)
            return True, msg

        # Validate date, operating hours, treatment duration, and recurring schedule via Flask BEFORE payment/OTP
        if draft.get("validatedScheduleKey") != _schedule_validation_key(draft):
            ok_sched, err_sched, clear_date = await self._validate_package_schedule(
                draft, locale, phone=state.lookup_access_phone or state.self_service_phone
            )
            if not ok_sched:
                draft.pop("slotTime", None)
                draft.pop("validatedScheduleKey", None)
                if clear_date:
                    draft.pop("startDate", None)
                    draft.pop("availableTimes", None)
                    msg = self._date_prompt(draft, prefix_error=err_sched)
                else:
                    await self._fetch_available_times_for_package(draft)
                    msg = await self._prompt_time_selection(draft, locale, prefix_error=err_sched)
                conversation.add_message("assistant", msg)
                return True, msg

        if not draft.get("method"):
            msg = "Vui lòng chọn phương thức thanh toán bên dưới:"
            conversation.add_message("assistant", msg)
            return True, msg

        # Re-quote before OTP so the customer sees the real amount before verification.
        quote_err = await self._refresh_quote(draft, force=True)
        if quote_err:
            msg = f"Không thể tính giá gói: {quote_err}"
            conversation.add_message("assistant", msg)
            return True, msg
        summary = self._purchase_summary(draft)

        # Verify phone + OTP only after all package details & schedule are validated
        phone, challenge_msg = await self._ensure_verified(message, state, conversation)
        if not phone:
            msg = summary + "\n" + (challenge_msg or "")
            conversation.history[-1][1] = msg
            return True, msg

        # Prepare PendingAction and ask for explicit confirmation with only validated details
        args: dict[str, Any] = {
            "phoneNumber": phone,
            "planId": draft["planId"],
            "shopId": draft["shopId"],
            "courseId": draft["courseId"],
            "startDate": draft["startDate"],
            "slotTime": draft["slotTime"],
            "method": draft["method"],
            "accessToken": state.lookup_access_token,
        }
        if draft.get("fixedWeekday") is not None:
            args["fixedWeekday"] = draft["fixedWeekday"]
        if draft.get("addOnIds"):
            args["addOnIds"] = list(draft["addOnIds"])
        # Price shown to the customer is the Flask quote; re-quote now so the summary can never be stale.
        quote_err = await self._refresh_quote(draft, force=True)
        if quote_err:
            msg = f"Không thể tính giá gói: {quote_err}"
            conversation.add_message("assistant", msg)
            return True, msg
        quote = draft["quote"]
        draft["confirmedTotal"] = quote["totalPrice"]

        state.pending_action = PendingAction(tool_name="purchasePackage", arguments=args)
        state.phase = ConversationPhase.CONFIRMING_ACTION
        msg = self._purchase_summary(draft) + "\nBạn xác nhận mua gói này chứ? (Trả lời 'Có' để xác nhận hoặc 'Không' để hủy)"
        conversation.add_message("assistant", msg)
        return True, msg
