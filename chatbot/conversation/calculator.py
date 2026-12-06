"""Policy calculations: when a customer asks "how much...", ask for one concrete number, then compute.

The formulas come from the published policies (docs/knowledge): member tiers, points,
refund R = P - U - D and the late-arrival rules. Nothing here touches booking state.
"""

import math
import re
from typing import Any

from chatbot.conversation.language import unaccent
from chatbot.conversation.smalltalk import late_arrival_reply

# tier: (spend threshold in VND, discount %, points multiplier)
TIERS: dict[str, tuple[int, int, float]] = {
    "Bronze": (0, 0, 1.0),
    "Silver": (10_000_000, 5, 1.2),
    "Gold": (30_000_000, 10, 1.5),
    "Platinum": (60_000_000, 15, 2.0),
}
_TIER_WORDS = {
    "bronze": "Bronze", "dong": "Bronze", "silver": "Silver", "bac": "Silver",
    "gold": "Gold", "vang": "Gold", "platinum": "Platinum", "bach kim": "Platinum",
}
POINTS_PER_10K = 1          # base earn rate: 1 point per 10,000 VND actually paid
POINT_VALUE = 100           # 1 point = 100 VND (100 points = 10,000 VND)
MAX_POINT_SHARE = 0.30      # points may pay at most 30% of the eligible invoice
DEPOSIT_RANGE = (0.20, 0.30)


def vnd(value: float) -> str:
    return f"{int(round(value)):,}".replace(",", ".") + "đ"


def _money(plain: str) -> list[int]:
    """Money amounts in the message, in order: 500k, 1,5 triệu, 500.000, 500000."""
    plain = re.sub(r"\d+\s*(?:diem|points?|pts|phut|min|ngay|days?|gio|h\b)", " ", plain)
    found: list[tuple[int, int]] = []
    for m in re.finditer(r"(\d+(?:[.,]\d+)?)\s*(trieu|tr\b|nghin|ngan|k\b)", plain):
        number = float(m.group(1).replace(",", "."))
        found.append((m.start(), int(number * (1_000_000 if m.group(2) in {"trieu", "tr"} else 1_000))))
    taken = [(m.start(), m.end()) for m in re.finditer(r"(\d+(?:[.,]\d+)?)\s*(trieu|tr\b|nghin|ngan|k\b)", plain)]
    for m in re.finditer(r"(?<![\d.,])(\d{1,3}(?:[.,]\d{3})+|\d{4,})(?![\d])", plain):
        if any(s <= m.start() < e for s, e in taken):
            continue
        value = int(re.sub(r"[.,]", "", m.group(1)))
        if value >= 1000:
            found.append((m.start(), value))
    return [value for _, value in sorted(found)]


def _first(pattern: str, plain: str) -> int | None:
    m = re.search(pattern, plain)
    return int(re.sub(r"[.,]", "", m.group(1))) if m else None


def _tier(plain: str) -> str | None:
    for word, name in _TIER_WORDS.items():
        if re.search(rf"\b{word}\b", plain):
            return name
    return None


def _kind(plain: str) -> str | None:
    quantity = bool(re.search(r"\b(?:bao nhieu|may|tinh|how much|how many|calculate|compute|duoc (?:giam|hoan|doi)|"
                              r"con lai|con bao)\b", plain)) or bool(_money(plain)) or bool(
        re.search(r"\d+\s*diem", plain))
    if not quantity:
        return None
    if re.search(r"\b(?:hoan|refund|tra lai tien)\b", plain):
        return "refund"
    if re.search(r"\b(?:coc|deposit)\b", plain):
        return "deposit"
    if re.search(r"\b(?:doi|dung|quy doi|redeem|use|tru)\b.{0,25}\b(?:diem|points?)\b|\b(?:diem|points?)\b.{0,25}"
                 r"\b(?:doi|dung|quy doi|redeem|tru)\b|\d+\s*diem.{0,30}(?:doi|dung|giam|tru|duoc)", plain):
        return "redeem"
    if re.search(r"\b(?:tich|cong|nhan|earn|duoc|se co|co)\b.{0,20}\b(?:diem|points?)\b|\b(?:diem|points?)\b.{0,20}"
                 r"\b(?:tich|cong|earn)\b", plain):
        return "earn"
    if re.search(r"\b(?:len hang|nang hang|thang hang|hang gi|hang nao|dat hang|tier)\b", plain) and _money(plain):
        return "rank"
    if re.search(r"\b(?:giam|discount|uu dai)\b", plain) and (_tier(plain) or re.search(r"\b(?:hang|thanh vien|member)", plain)):
        return "discount"
    return None


def calculation_kind(message: str) -> str | None:
    return _kind(unaccent(message))


def has_numbers(message: str) -> bool:
    plain = unaccent(message)
    return bool(_money(plain) or re.search(r"\d+\s*(?:diem|points?|pts)", plain) or _tier(plain))


# ---------------------------------------------------------------------------------------------

def _ask(vi: bool, vi_text: str, en_text: str) -> str:
    return vi_text if vi else en_text


def calculate(message: str, pending: dict | None, vi: bool) -> tuple[str, dict | None] | None:
    """Return (reply, pending) or None when the message is not a calculation request.

    `pending` is what was collected so far (kind + numbers) when the previous turn asked for a number."""
    plain = unaccent(message)
    if pending and pending.get("kind") == "late":
        if len(plain) > 40:
            return None
        minutes = [int(n) for n in re.findall(r"(\d{1,3})\s*(?:phut|p\b|min)", plain)]
        if not minutes:
            return None
        delay, length = (min(minutes), max(minutes)) if len(minutes) > 1 else (minutes[0], None)
        synthetic = f"tre {delay} phut" + (f" lieu trinh {length} phut" if length else "")
        return late_arrival_reply(synthetic, vi), None
    kind = _kind(plain)
    params: dict[str, Any] = {}
    if pending and kind is None and not has_numbers(message):
        return None
    if pending and (kind is None or kind == pending.get("kind")):
        kind = pending["kind"]
        params = dict(pending.get("params") or {})
    if kind is None:
        return None
    money = _money(plain)
    points = _first(r"(\d+(?:[.,]\d{3})*)\s*(?:diem|points?|pts)\b", plain)
    tier = _tier(plain) or params.get("tier")
    if tier:
        params["tier"] = tier

    if kind == "earn":
        amount = params.get("amount") or (money[0] if money else None)
        if not amount:
            return _ask(vi, "Để tính điểm tích lũy mình cần một con số cụ thể: hóa đơn bạn thực trả là bao nhiêu? "
                             "(ví dụ: 500.000đ, và nếu biết thì cho mình hạng thành viên: Bronze/Silver/Gold/Platinum)",
                        "To work out earned points I need one number: how much do you actually pay on the invoice? "
                        "(e.g. 500,000 VND, and your tier if you know it: Bronze/Silver/Gold/Platinum)"), \
                {"kind": kind, "params": params}
        rows = []
        for name, (_, _, mult) in TIERS.items():
            if tier and name != tier:
                continue
            rows.append((name, math.floor(amount / 10_000 * mult)))
        formula = _ask(vi, "Công thức: điểm = (số tiền thực trả ÷ 10.000) × hệ số hạng (Bronze 1x, Silver 1,2x, Gold 1,5x, Platinum 2x), "
                           "tính trên tiền thực trả (phần trả bằng điểm không được cộng điểm).",
                       "Formula: points = (amount actually paid ÷ 10,000) × tier multiplier (Bronze 1x, Silver 1.2x, Gold 1.5x, "
                       "Platinum 2x), on money actually paid (the part paid with points earns nothing).")
        lines = [f"• {name}: {p} " + _ask(vi, "điểm", "points") for name, p in rows]
        head = _ask(vi, f"Với hóa đơn {vnd(amount)} thực trả:", f"For an invoice of {vnd(amount)} actually paid:")
        return head + "\n" + "\n".join(lines) + "\n" + formula, None

    if kind == "discount":
        amount = params.get("amount") or (money[0] if money else None)
        if not amount:
            return _ask(vi, "Để tính mức giảm theo hạng thành viên, bạn cho mình một số cụ thể: giá trị hóa đơn là bao nhiêu? "
                             "(ví dụ: 1.000.000đ)",
                        "To calculate the member discount, give me one number: what is the invoice amount? (e.g. 1,000,000 VND)"), \
                {"kind": kind, "params": params}
        lines = []
        for name, (_, pct, _) in TIERS.items():
            if tier and name != tier:
                continue
            lines.append(f"• {name}: " + _ask(vi, f"giảm {pct}% = {vnd(amount * pct / 100)}, còn phải trả {vnd(amount * (100 - pct) / 100)}",
                                              f"{pct}% off = {vnd(amount * pct / 100)}, you pay {vnd(amount * (100 - pct) / 100)}"))
        return _ask(vi, f"Với hóa đơn {vnd(amount)}:", f"For an invoice of {vnd(amount)}:") + "\n" + "\n".join(lines), None

    if kind == "redeem":
        pts = params.get("points") or points
        if not pts:
            return _ask(vi, "Để tính đổi điểm, bạn cho mình số điểm hiện có (ví dụ: 500 điểm), và nếu có thì cả giá trị hóa đơn.",
                        "To work out a redemption, tell me how many points you have (e.g. 500 points) and, if you can, the invoice amount."), \
                {"kind": kind, "params": params}
        params["points"] = pts
        value = pts * POINT_VALUE
        invoice = params.get("amount") or (money[0] if money else None)
        out = _ask(vi, f"{pts:,} điểm = {vnd(value)} (100 điểm = 10.000đ).".replace(",", "."),
                   f"{pts:,} points = {vnd(value)} (100 points = 10,000 VND).")
        if invoice:
            base = invoice * (100 - TIERS[tier][1]) / 100 if tier else invoice
            cap = base * MAX_POINT_SHARE
            usable = min(value, cap)
            points_used = math.floor(usable / POINT_VALUE)
            out += _ask(vi,
                        f"\nHóa đơn {vnd(invoice)}" + (f", sau giảm hạng {tier} còn {vnd(base)}" if tier else "")
                        + f". Điểm chỉ được trả tối đa 30% = {vnd(cap)}, nên dùng được {points_used:,} điểm (= {vnd(points_used * POINT_VALUE)}); "
                          f"bạn trả thêm {vnd(base - points_used * POINT_VALUE)}.".replace(",", "."),
                        f"\nInvoice {vnd(invoice)}" + (f", {vnd(base)} after the {tier} discount" if tier else "")
                        + f". Points can pay at most 30% = {vnd(cap)}, so you can use {points_used:,} points "
                          f"(= {vnd(points_used * POINT_VALUE)}); you pay {vnd(base - points_used * POINT_VALUE)} more.")
            return out, None
        return out + _ask(vi, "\nLưu ý: điểm chỉ được dùng tối đa 30% hóa đơn (sau giảm giá hạng). Cho mình giá trị hóa đơn, "
                              "mình tính luôn số điểm dùng được và số tiền còn phải trả.",
                          "\nNote: points can pay at most 30% of the invoice (after the tier discount). Give me the invoice amount "
                          "and I'll work out the usable points and what you still pay."), {"kind": kind, "params": params}

    if kind == "refund":
        paid = params.get("paid") or (money[0] if money else None)
        used_raw = params.get("used") or (money[1] if len(money) > 1 else None)
        if not paid:
            return _ask(vi, "Để tính tiền hoàn, bạn cho mình số tiền đã thanh toán (P) là bao nhiêu? Nếu đã dùng một phần, "
                             "cho mình thêm giá trị phần đã dùng (U). Ví dụ: “đã trả 5.000.000đ, đã dùng 2.000.000đ”.",
                        "To work out a refund, how much did you pay (P)? If you used part of it, also give the used value (U). "
                        "e.g. “paid 5,000,000, used 2,000,000”."), {"kind": kind, "params": params}
        params["paid"] = paid
        used_said = bool(re.search(r"\b(?:da dung|da su dung|dung roi|used)\b", plain))
        if used_raw is None and used_said:
            return _ask(vi, f"Bạn đã trả {vnd(paid)}. Phần dịch vụ đã dùng có giá trị bao nhiêu (U)? Cho mình số cụ thể, mình tính luôn.",
                        f"You paid {vnd(paid)}. What is the value of what you already used (U)? Give me a number and I'll calculate."), \
                {"kind": kind, "params": params}
        used = used_raw or 0
        refund = max(paid - used, 0)
        text = _ask(vi,
                    f"Công thức: R = P − U − D\n• P (đã trả) = {vnd(paid)}\n• U (đã dùng) = {vnd(used)}\n• D (khấu trừ hợp lệ đã thỏa thuận) = 0đ "
                    f"(nếu có khoản khấu trừ đã thỏa thuận rõ, cho mình số để tính lại)\n→ Tiền hoàn R = {vnd(refund)}",
                    f"Formula: R = P − U − D\n• P (paid) = {vnd(paid)}\n• U (used) = {vnd(used)}\n• D (agreed deductions) = 0\n"
                    f"→ Refund R = {vnd(refund)}")
        if not used_raw:
            text += _ask(vi, "\n(Chưa sử dụng nên hoàn toàn bộ. Nếu đã dùng một phần, cho mình giá trị đã dùng để tính lại.)",
                         "\n(Nothing used, so a full refund. If you used part, tell me its value and I'll recalculate.)")
        return text, None

    if kind == "deposit":
        price = params.get("price") or (money[0] if money else None)
        if not price:
            return _ask(vi, "Để tính tiền đặt cọc, bạn cho mình giá trị dịch vụ là bao nhiêu? (ví dụ: 1.200.000đ)",
                        "To work out the deposit, what is the service value? (e.g. 1,200,000 VND)"), {"kind": kind, "params": params}
        lo, hi = DEPOSIT_RANGE
        return _ask(vi, f"Đặt cọc đề xuất 20–30% giá trị dịch vụ: với {vnd(price)} là từ {vnd(price * lo)} đến {vnd(price * hi)}. "
                        f"Khoản cọc được trừ vào hóa đơn cuối, nên còn phải trả {vnd(price * (1 - hi))}–{vnd(price * (1 - lo))}.",
                    f"The suggested deposit is 20–30% of the service value: for {vnd(price)} that is {vnd(price * lo)} to {vnd(price * hi)}, "
                    f"deducted from the final bill, leaving {vnd(price * (1 - hi))}–{vnd(price * (1 - lo))} to pay."), None

    if kind == "rank":
        spend = params.get("spend") or (money[0] if money else None)
        if not spend:
            return _ask(vi, "Để biết hạng thành viên, bạn cho mình tổng chi tiêu trong 12 tháng gần nhất là bao nhiêu? (ví dụ: 15.000.000đ)",
                        "To find your tier, what is your total spend in the last 12 months? (e.g. 15,000,000 VND)"), {"kind": kind, "params": params}
        current = max((n for n, (t, _, _) in TIERS.items() if spend >= t), key=lambda n: TIERS[n][0])
        names = list(TIERS)
        idx = names.index(current)
        _, pct, mult = TIERS[current]
        text = _ask(vi, f"Chi tiêu {vnd(spend)} trong 12 tháng → hạng {current} (giảm {pct}%, tích điểm {mult}x).",
                    f"A 12-month spend of {vnd(spend)} → {current} tier ({pct}% off, {mult}x points).")
        if idx + 1 < len(names):
            nxt = names[idx + 1]
            text += _ask(vi, f" Cần thêm {vnd(TIERS[nxt][0] - spend)} để lên {nxt}.", f" {vnd(TIERS[nxt][0] - spend)} more to reach {nxt}.")
        return text, None
    return None
