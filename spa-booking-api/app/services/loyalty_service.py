"""Spend-based loyalty: Reward Points to spend, Tier Points (rolling 12-month spend) to rank.

All money is whole VND and all arithmetic is integer, so rounding is always "down".
"""
from datetime import datetime, timedelta

from sqlalchemy import func

from app.extensions import db
from app.models.customer import Customer
from app.models.payment import LoyaltyEntry
from app.services.profile_service import profile_ids
from app.utils.errors import BusinessRuleViolation

# name, minimum spend over the rank window, earn multiplier in thousandths, member discount in percent.
TIERS = (
    {'name': 'Bronze', 'minSpend': 0, 'multiplierMilli': 1000, 'discountPct': 0},
    {'name': 'Silver', 'minSpend': 10_000_000, 'multiplierMilli': 1200, 'discountPct': 5},
    {'name': 'Gold', 'minSpend': 30_000_000, 'multiplierMilli': 1500, 'discountPct': 10},
    {'name': 'Platinum', 'minSpend': 60_000_000, 'multiplierMilli': 2000, 'discountPct': 15},
)
VND_PER_TIER_POINT = 10_000
POINT_VALUE_VND = 100          # 100 Reward Points = 10,000 VND
MAX_REDEEM_PERCENT = 30        # of the bill after the member discount
POINT_LIFETIME = timedelta(days=365)
RANK_WINDOW = timedelta(days=365)
EXPIRY_WARNING = timedelta(days=30)
_LOT_KINDS = ('earn', 'restore_redeem')


def tier_for_spend(spend):
    chosen = TIERS[0]
    for tier in TIERS:
        if spend >= tier['minSpend']:
            chosen = tier
    return chosen


def tier_by_name(name):
    return next((tier for tier in TIERS if tier['name'] == name), TIERS[0])


def reward_points_for(amount, tier):
    """floor(amount / 10,000 * multiplier)."""
    return amount * tier['multiplierMilli'] // (VND_PER_TIER_POINT * 1000)


def max_redeemable_points(amount_after_discount):
    return amount_after_discount * MAX_REDEEM_PERCENT // 100 // POINT_VALUE_VND


def spend_in_window(customer_id, now=None):
    now = now or datetime.utcnow()
    total = db.session.query(func.coalesce(func.sum(LoyaltyEntry.spend), 0)).filter(
        LoyaltyEntry.customer_id.in_(profile_ids(customer_id)),
        LoyaltyEntry.kind.in_(('earn', 'reverse_earn')),
        LoyaltyEntry.created_at >= now - RANK_WINDOW,
    ).scalar()
    return int(total or 0)


def point_balance(customer_id, now=None):
    now = now or datetime.utcnow()
    total = db.session.query(func.coalesce(func.sum(LoyaltyEntry.remaining), 0)).filter(
        LoyaltyEntry.customer_id.in_(profile_ids(customer_id)),
        LoyaltyEntry.kind.in_(_LOT_KINDS),
        LoyaltyEntry.expires_at > now,
    ).scalar()
    return int(total or 0)


def current_tier(customer_id, now=None):
    return tier_for_spend(spend_in_window(customer_id, now))


def refresh_rank(customer, now=None):
    tier = current_tier(customer.id, now)
    # Every phone in a profile shows the profile's rank.
    for member in Customer.query.filter(Customer.id.in_(profile_ids(customer.id))).all():
        member.member_rank = tier['name']
    customer.member_rank = tier['name']
    return tier


def _lots(customer_id, now):
    return LoyaltyEntry.query.filter(
        LoyaltyEntry.customer_id.in_(profile_ids(customer_id)),
        LoyaltyEntry.kind.in_(_LOT_KINDS),
        LoyaltyEntry.remaining > 0,
        LoyaltyEntry.expires_at > now,
    ).order_by(LoyaltyEntry.expires_at, LoyaltyEntry.id).all()


def redeem(customer_id, payment, points, now=None):
    """Spend points from the lots that expire first."""
    if points <= 0:
        return
    now = now or datetime.utcnow()
    needed = points
    for lot in _lots(customer_id, now):
        take = min(lot.remaining, needed)
        lot.remaining -= take
        needed -= take
        if needed == 0:
            break
    if needed:
        raise BusinessRuleViolation('INSUFFICIENT_POINTS', 'Not enough Reward Points for this payment')
    db.session.add(LoyaltyEntry(
        customer_id=customer_id, payment_id=payment.id, kind='redeem',
        reward_points=-points, created_at=now, note='Redeemed at payment',
    ))


def earn(customer, payment, now=None):
    now = now or datetime.utcnow()
    existing = LoyaltyEntry.query.filter_by(payment_id=payment.id, kind='earn').first()
    if existing is not None:
        return existing.reward_points
    tier = tier_by_name(payment.tier_name)
    points = reward_points_for(payment.amount, tier)
    db.session.add(LoyaltyEntry(
        customer_id=customer.id, payment_id=payment.id, kind='earn',
        reward_points=points, spend=payment.amount, remaining=points,
        expires_at=now + POINT_LIFETIME, created_at=now, note='Earned from payment',
    ))
    db.session.flush()
    refresh_rank(customer, now)
    return points


def earn_completed_booking(booking, now=None):
    """Credit a paid service once, in the checkout transaction.

    Package visits are prepaid and have no separate purchase price to earn on.
    """
    if booking.status not in ('COMPLETED', 'CheckedOut') or booking.package_id is not None:
        return 0
    now = now or datetime.utcnow()
    payment = next((p for p in booking.payments if p.status == 'paid'), None)
    if payment is not None:
        customer = db.session.get(Customer, payment.customer_id)
        return earn(customer, payment, now)
    attempt = next((p for p in booking.payment_attempts if p.status == 'PAID'), None)
    if attempt is None:
        return 0
    existing = LoyaltyEntry.query.filter_by(payment_attempt_id=attempt.id, kind='earn').first()
    if existing is not None:
        return existing.reward_points
    customer = db.session.get(Customer, booking.customer_id)
    tier = current_tier(customer.id, now)
    points = reward_points_for(attempt.amount, tier)
    db.session.add(LoyaltyEntry(
        customer_id=customer.id, payment_attempt_id=attempt.id, kind='earn',
        reward_points=points, spend=attempt.amount, remaining=points,
        expires_at=now + POINT_LIFETIME, created_at=now,
        note='Earned from completed service',
    ))
    db.session.flush()
    refresh_rank(customer, now)
    return points


def reverse(customer, payment, now=None):
    """Undo a refunded payment: take back what it earned (as far as unspent) and give back what it spent."""
    now = now or datetime.utcnow()
    lot = LoyaltyEntry.query.filter_by(payment_id=payment.id, kind='earn').first()
    if lot is not None:
        removed = min(lot.remaining, lot.reward_points)
        lot.remaining -= removed
        db.session.add(LoyaltyEntry(
            customer_id=customer.id, payment_id=payment.id, kind='reverse_earn',
            reward_points=-removed, spend=-payment.amount, created_at=now, note='Payment refunded',
        ))
    if payment.points_used:
        db.session.add(LoyaltyEntry(
            customer_id=customer.id, payment_id=payment.id, kind='restore_redeem',
            reward_points=payment.points_used, remaining=payment.points_used,
            expires_at=now + POINT_LIFETIME, created_at=now, note='Points returned after refund',
        ))
    db.session.flush()
    refresh_rank(customer, now)


def summary(customer, now=None):
    now = now or datetime.utcnow()
    spend = spend_in_window(customer.id, now)
    tier = tier_for_spend(spend)
    next_tier = next((t for t in TIERS if t['minSpend'] > spend), None)
    expiring = db.session.query(func.coalesce(func.sum(LoyaltyEntry.remaining), 0)).filter(
        LoyaltyEntry.customer_id.in_(profile_ids(customer.id)),
        LoyaltyEntry.kind.in_(_LOT_KINDS),
        LoyaltyEntry.expires_at > now,
        LoyaltyEntry.expires_at <= now + EXPIRY_WARNING,
    ).scalar()
    recent = LoyaltyEntry.query.filter(LoyaltyEntry.customer_id.in_(profile_ids(customer.id))).order_by(
        LoyaltyEntry.created_at.desc(), LoyaltyEntry.id.desc()).limit(10).all()
    total_earned = db.session.query(func.coalesce(func.sum(LoyaltyEntry.reward_points), 0)).filter(
        LoyaltyEntry.customer_id.in_(profile_ids(customer.id)),
        LoyaltyEntry.kind.in_(_LOT_KINDS),
    ).scalar()
    total_redeemed = db.session.query(func.coalesce(func.sum(-LoyaltyEntry.reward_points), 0)).filter(
        LoyaltyEntry.customer_id.in_(profile_ids(customer.id)),
        LoyaltyEntry.kind == 'redeem',
    ).scalar()
    return {
        'customerId': customer.id,
        'rank': tier['name'],
        'discountPercent': tier['discountPct'],
        'earnMultiplier': tier['multiplierMilli'] / 1000,
        'rewardPoints': point_balance(customer.id, now),
        'rewardPointValue': POINT_VALUE_VND,
        'maxRedeemPercent': MAX_REDEEM_PERCENT,
        'pointLifetimeDays': POINT_LIFETIME.days,
        'totalPointsEarned': int(total_earned or 0),
        'totalPointsRedeemed': int(total_redeemed or 0),
        'expiringSoonPoints': int(expiring or 0),
        'tierPoints': spend // VND_PER_TIER_POINT,
        'spendLast12Months': spend,
        'nextRank': None if next_tier is None else {
            'name': next_tier['name'],
            'spendNeeded': next_tier['minSpend'] - spend,
        },
        'tiers': [{
            'name': t['name'],
            'minSpend': t['minSpend'],
            'discountPercent': t['discountPct'],
            'earnMultiplier': t['multiplierMilli'] / 1000,
        } for t in TIERS],
        'recent': [{
            'kind': entry.kind, 'rewardPoints': entry.reward_points, 'spend': entry.spend,
            'note': entry.note, 'createdAt': entry.created_at.isoformat() if entry.created_at else None,
        } for entry in recent],
    }


def empty_summary():
    first, second = TIERS[0], TIERS[1]
    return {
        'customerId': None, 'rank': first['name'], 'discountPercent': first['discountPct'],
        'earnMultiplier': first['multiplierMilli'] / 1000, 'rewardPoints': 0,
        'rewardPointValue': POINT_VALUE_VND, 'maxRedeemPercent': MAX_REDEEM_PERCENT,
        'pointLifetimeDays': POINT_LIFETIME.days,
        'totalPointsEarned': 0, 'totalPointsRedeemed': 0,
        'expiringSoonPoints': 0, 'tierPoints': 0,
        'spendLast12Months': 0,
        'nextRank': {'name': second['name'], 'spendNeeded': second['minSpend']},
        'tiers': [{
            'name': t['name'],
            'minSpend': t['minSpend'],
            'discountPercent': t['discountPct'],
            'earnMultiplier': t['multiplierMilli'] / 1000,
        } for t in TIERS],
        'recent': [],
    }
