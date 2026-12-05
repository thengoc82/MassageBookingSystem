from tests.conftest import customer_headers
"""Tests for weekly recurring massage packages: recurrence, availability, payment, lifecycle, makeup, and loyalty."""
from datetime import date, datetime, time, timedelta

import pytest
from flask_jwt_extended import create_access_token

from app.extensions import db
from app.models.appointment_hold import AppointmentHold, utc_now
from app.models.booking import Booking
from app.models.course import Course
from app.models.package import MembershipPackage
from app.models.package_plan import PackagePlan
from app.models.payment import LoyaltyEntry, Payment
from app.models.payment_attempt import PaymentAttempt
from app.models.therapist_shift import TherapistShift
from app.services import booking_service, weekly_package_service
from app.utils.booking_clock import BOOKING_ZONE
from app.utils.errors import ValidationError

PHONE = '0987654321'


def _admin():
    return {'Authorization': f"Bearer {create_access_token(identity={'role': 'admin', 'type': 'admin', 'username': 'admin'})}"}


def _customer(phone=PHONE):
    return {'Authorization': f"Bearer {create_access_token(identity={'role': 'customer', 'type': 'customer_access', 'phone': phone})}"}


def _next_weekday(weekday: int, min_offset_days: int = 2) -> date:
    d = date.today() + timedelta(days=min_offset_days)
    while d.weekday() != weekday:
        d += timedelta(days=1)
    return d


@pytest.fixture
def weekly_plan(client, sample_shop, sample_courses, sample_therapists):
    res = client.post('/api/admin/package-plans', json={
        'name': 'Weekly Full Body Massage',
        'description': 'Customer-selected weekly massage',
        'packageType': 'weekly',
        'sessionsPerWeek': 1,
        'durationValue': 3,
        'durationUnit': 'weeks',
        'serviceDuration': 60,
        'price': 2400000,
        'cancelDeadlineHours': 2,
        'allowMakeup': True,
        'maxMakeupSessions': 2,
        'expireUnusedSessions': True,
        'isActive': True,
    }, headers=_admin())
    assert res.status_code == 201
    data = res.get_json()['data']
    assert data['fixedWeekday'] is None and data['fixedTime'] is None
    assert data['shopId'] is None and data['courseId'] is None
    return data


# ── 1. Recurrence Calculation ──────────────────────────────────────────────────

def test_recurrence_calendar_months_weeks_month_end_and_leap_year():
    # Weekly Saturday for 3 months starting Dec 12, 2026
    end_3m, occ_3m = weekly_package_service.generate_weekly_occurrences(date(2026, 12, 12), 5, 3, 'months')
    assert end_3m == date(2027, 3, 11)
    assert occ_3m[0] == date(2026, 12, 12)
    assert all(d.weekday() == 5 and d <= end_3m for d in occ_3m)
    assert len(occ_3m) == 13

    # 1-week duration -> 1 occurrence
    end_1w, occ_1w = weekly_package_service.generate_weekly_occurrences(date(2026, 12, 14), 0, 1, 'weeks')
    assert end_1w == date(2026, 12, 20)
    assert occ_1w == [date(2026, 12, 14)]

    # 1-month and 6-month durations on Wednesday (weekday=2)
    end_1m, occ_1m = weekly_package_service.generate_weekly_occurrences(date(2026, 12, 16), 2, 1, 'months')
    assert end_1m == date(2027, 1, 15)
    assert len(occ_1m) == 5

    end_6m, occ_6m = weekly_package_service.generate_weekly_occurrences(date(2026, 12, 16), 2, 6, 'months')
    assert end_6m == date(2027, 6, 15)
    assert len(occ_6m) == 26

    # Month-end clamping: Jan 31 -> Feb 28 (non-leap 2026) -> end_date Feb 27
    end_me, _ = weekly_package_service.generate_weekly_occurrences(date(2026, 1, 31), 5, 1, 'months')
    assert end_me == date(2026, 2, 27)

    # Leap year: Feb 29, 2024 + 12 months -> Feb 28, 2025 -> end_date Feb 27
    end_leap, _ = weekly_package_service.generate_weekly_occurrences(date(2024, 2, 29), 3, 12, 'months')
    assert end_leap == date(2025, 2, 27)

    # Mismatched weekday rejected
    with pytest.raises(ValidationError):
        weekly_package_service.generate_weekly_occurrences(date(2026, 12, 13), 5, 1, 'months')


def test_timezone_is_asia_ho_chi_minh():
    assert str(BOOKING_ZONE) == 'Asia/Ho_Chi_Minh'


# ── 2. Availability Validation & Atomic Reservation ────────────────────────────

def test_preview_and_atomic_rollback_when_one_date_conflicts(client, sample_shop, sample_courses, sample_therapists, weekly_plan):
    sat = _next_weekday(5)
    # Remove all therapists except one, and book that one therapist on week 2 Saturday at 14:00
    for t in sample_therapists[1:]:
        t.status = 'inactive'
    db.session.commit()

    week2 = sat + timedelta(days=7)
    conflict = client.post('/api/bookings', json={
        'phoneNumber': '0911111111',
        'shopId': sample_shop.id,
        'numberOfPeople': 1,
        'courseId': sample_courses[0].id,
        'bookingDate': week2.isoformat(),
        'startTime': '14:00',
        'duration': 60,
    }, headers=customer_headers('0911111111'))
    assert conflict.status_code == 201

    preview = client.get(
        f"/api/packages/plans/{weekly_plan['planId']}/preview",
        query_string={
            'startDate': sat.isoformat(),
            'shopId': sample_shop.id,
            'courseId': sample_courses[0].id,
            'slotTime': '14:00',
            'weekday': 5,
        },
    ).get_json()['data']
    assert preview['totalSessions'] == 3
    assert preview['allAvailable'] is False
    assert [u['date'] for u in preview['unavailableDates']] == [week2.isoformat()]

    # Checkout must reject and roll back completely (0 packages, 0 weekly bookings)
    buy = client.post('/api/packages', json={
        'phoneNumber': PHONE,
        'planId': weekly_plan['planId'],
        'shopId': sample_shop.id,
        'courseId': sample_courses[0].id,
        'fixedWeekday': 5,
        'slotTime': '14:00',
        'startDate': sat.isoformat(),
        'method': 'qr',
    }, headers=_customer())
    assert buy.status_code == 422
    assert MembershipPackage.query.count() == 0
    assert Booking.query.filter_by(package_kind='weekly').count() == 0


def test_rejects_when_therapist_lacks_qualification_or_branch_closed(client, sample_shop, sample_courses, sample_therapists, weekly_plan):
    sat = _next_weekday(5)
    # Strip qualification from all therapists
    for t in sample_therapists:
        t.qualified_courses = []
    db.session.commit()

    preview = client.get(
        f"/api/packages/plans/{weekly_plan['planId']}/preview",
        query_string={
            'startDate': sat.isoformat(),
            'shopId': sample_shop.id,
            'courseId': sample_courses[0].id,
            'slotTime': '14:00',
            'weekday': 5,
        },
    ).get_json()['data']
    assert preview['allAvailable'] is False

    # Restore qualification, close shop
    for t in sample_therapists:
        t.qualified_courses = sample_courses
    sample_shop.status = 'Closed'
    db.session.commit()

    buy = client.post('/api/packages', json={
        'phoneNumber': PHONE,
        'planId': weekly_plan['planId'],
        'shopId': sample_shop.id,
        'courseId': sample_courses[0].id,
        'fixedWeekday': 5,
        'slotTime': '14:00',
        'startDate': sat.isoformat(),
        'method': 'qr',
    }, headers=_customer())
    assert buy.status_code == 422
    assert MembershipPackage.query.count() == 0


def test_active_hold_conflict_and_competing_purchase(client, sample_shop, sample_courses, sample_therapists, weekly_plan):
    sat = _next_weekday(5)
    # Only 1 therapist active
    for t in sample_therapists[1:]:
        t.status = 'inactive'
    db.session.commit()

    # First customer reserves via QR (holds all 3 Saturdays as PENDING_PAYMENT + ACTIVE holds)
    buy1 = client.post('/api/packages', json={
        'phoneNumber': PHONE,
        'planId': weekly_plan['planId'],
        'shopId': sample_shop.id,
        'courseId': sample_courses[0].id,
        'fixedWeekday': 5,
        'slotTime': '14:00',
        'startDate': sat.isoformat(),
        'method': 'qr',
    }, headers=_customer())
    assert buy1.status_code == 201
    assert Booking.query.filter_by(package_kind='weekly', status='PENDING_PAYMENT').count() == 3

    # Second customer competing for the same Saturday schedule must be rejected
    buy2 = client.post('/api/packages', json={
        'phoneNumber': '0912345678',
        'planId': weekly_plan['planId'],
        'shopId': sample_shop.id,
        'courseId': sample_courses[0].id,
        'fixedWeekday': 5,
        'slotTime': '14:00',
        'startDate': sat.isoformat(),
        'method': 'qr',
    }, headers=_customer('0912345678'))
    assert buy2.status_code == 422
    assert MembershipPackage.query.count() == 1


# ── 3. Payment, Expiration & Activation ────────────────────────────────────────

def test_weekly_qr_payment_success_duplicate_and_loyalty(client, sample_shop, sample_courses, weekly_plan):
    sat = _next_weekday(5)
    buy = client.post('/api/packages', json={
        'phoneNumber': PHONE,
        'planId': weekly_plan['planId'],
        'shopId': sample_shop.id,
        'courseId': sample_courses[0].id,
        'fixedWeekday': 5,
        'slotTime': '14:00',
        'startDate': sat.isoformat(),
        'method': 'qr',
    }, headers=_customer())
    assert buy.status_code == 201
    pkg = buy.get_json()['data']
    package_id = pkg['packageId']
    assert pkg['status'] == 'pending' and pkg['paymentStatus'] == 'UNPAID'
    assert LoyaltyEntry.query.filter_by(kind='earn').count() == 0

    invoice = client.get(f'/api/packages/{package_id}/payment', headers=_customer()).get_json()['data']
    tx_ref = invoice['payment']['transactionRef']

    sim = client.post(f'/api/packages/{package_id}/payment/simulate', json={
        'outcome': 'success', 'amount': 2400000, 'transactionRef': tx_ref, 'idempotencyKey': 'wk-qr-1',
    }, headers=_customer())
    assert sim.status_code == 200
    data = sim.get_json()['data']
    assert data['payment']['status'] == 'PAID'
    assert data['package']['status'] == 'active'
    assert data['package']['paymentStatus'] == 'PAID'
    assert Booking.query.filter_by(package_id=package_id, status='CONFIRMED').count() == 3
    assert AppointmentHold.query.filter_by(status='CONVERTED').count() == 3
    assert LoyaltyEntry.query.filter_by(kind='earn').count() == 1

    # Duplicate/idempotent replay does not award extra loyalty points or duplicate payment
    replay = client.post(f'/api/packages/{package_id}/payment/simulate', json={
        'outcome': 'success', 'amount': 2400000, 'transactionRef': tx_ref, 'idempotencyKey': 'wk-qr-1',
    }, headers=_customer())
    assert replay.status_code == 200 and replay.get_json()['data']['idempotentReplay'] is True
    assert LoyaltyEntry.query.filter_by(kind='earn').count() == 1

    # Completing an individual weekly appointment awards 0 extra loyalty points
    first_booking = Booking.query.filter_by(package_id=package_id).order_by(Booking.booking_date).first()
    assert client.patch(f'/api/admin/bookings/{first_booking.id}/checkin', headers=_admin()).status_code == 200
    assert client.patch(f'/api/admin/bookings/{first_booking.id}/checkout', headers=_admin()).status_code == 200
    assert LoyaltyEntry.query.filter_by(kind='earn').count() == 1


def test_weekly_qr_failure_and_expiration_releases_holds(client, sample_shop, sample_courses, weekly_plan):
    sat = _next_weekday(5)
    pkg = client.post('/api/packages', json={
        'phoneNumber': PHONE,
        'planId': weekly_plan['planId'],
        'shopId': sample_shop.id,
        'courseId': sample_courses[0].id,
        'fixedWeekday': 5,
        'slotTime': '14:00',
        'startDate': sat.isoformat(),
        'method': 'qr',
    }, headers=_customer()).get_json()['data']
    package_id = pkg['packageId']

    fail = client.post(f'/api/packages/{package_id}/payment/simulate', json={
        'outcome': 'failure', 'amount': 2400000,
    }, headers=_customer())
    assert fail.status_code == 200
    assert db.session.get(MembershipPackage, package_id).status == 'pending'
    assert LoyaltyEntry.query.filter_by(kind='earn').count() == 0

    retry = client.post(f'/api/packages/{package_id}/payment/attempts', headers=_customer())
    assert retry.status_code == 200
    attempt2 = PaymentAttempt.query.filter_by(package_id=package_id, status='PENDING').first()
    attempt2.expires_at = utc_now() - timedelta(minutes=1)
    db.session.commit()

    expired = client.post(f'/api/packages/{package_id}/payment/simulate', json={
        'outcome': 'success', 'amount': 2400000, 'transactionRef': attempt2.transaction_ref,
    }, headers=_customer())
    assert expired.status_code == 422
    assert db.session.get(MembershipPackage, package_id).status == 'expired'
    assert Booking.query.filter_by(package_id=package_id, status='EXPIRED').count() == 3
    assert AppointmentHold.query.filter_by(status='ACTIVE').count() == 0


def test_weekly_cash_purchase_and_admin_confirm(client, sample_shop, sample_courses, weekly_plan):
    sat = _next_weekday(5)
    pkg = client.post('/api/packages', json={
        'phoneNumber': PHONE,
        'planId': weekly_plan['planId'],
        'shopId': sample_shop.id,
        'courseId': sample_courses[0].id,
        'fixedWeekday': 5,
        'slotTime': '14:00',
        'startDate': sat.isoformat(),
        'method': 'cash',
    }, headers=_customer()).get_json()['data']
    package_id = pkg['packageId']
    assert pkg['status'] == 'pending' and pkg['paymentStatus'] == 'UNPAID'
    assert Booking.query.filter_by(package_id=package_id, status='PENDING_PAYMENT').count() == 3
    assert LoyaltyEntry.query.filter_by(kind='earn').count() == 0

    confirm = client.patch(f'/api/admin/packages/{package_id}/confirm', headers=_admin())
    assert confirm.status_code == 200
    data = confirm.get_json()['data']
    assert data['status'] == 'active' and data['paymentStatus'] == 'PAID'
    assert Booking.query.filter_by(package_id=package_id, status='CONFIRMED').count() == 3
    assert LoyaltyEntry.query.filter_by(kind='earn').count() == 1


# ── 4. Cancellation & Makeup Sessions ──────────────────────────────────────────

def test_weekly_early_cancel_grants_makeup_credit_and_late_cancel_forfeits(client, sample_shop, sample_courses, weekly_plan):
    sat = _next_weekday(5, min_offset_days=7)
    pkg = client.post('/api/packages', json={
        'phoneNumber': PHONE,
        'planId': weekly_plan['planId'],
        'shopId': sample_shop.id,
        'courseId': sample_courses[0].id,
        'fixedWeekday': 5,
        'slotTime': '14:00',
        'startDate': sat.isoformat(),
        'method': 'cash',
    }, headers=_customer()).get_json()['data']
    package_id = pkg['packageId']
    client.patch(f'/api/admin/packages/{package_id}/confirm', headers=_admin())

    bookings = Booking.query.filter_by(package_id=package_id).order_by(Booking.booking_date).all()
    assert len(bookings) == 3

    # Early cancel week 1 (> 2 hours before start) -> grants 1 makeup credit, package stays active, other weeks untouched
    res = client.patch(f'/api/bookings/{bookings[0].id}/cancel', headers=_customer())
    assert res.status_code == 200
    assert db.session.get(Booking, bookings[0].id).late_cancel is False
    updated = client.get(f'/api/packages/{package_id}', headers=_customer()).get_json()['data']
    assert updated['status'] == 'active'
    assert updated['makeupCredits'] == 1
    assert Booking.query.filter_by(package_id=package_id, status='CONFIRMED').count() == 2

    # Book makeup session on a different day within validity period
    makeup_day = (sat + timedelta(days=2)).isoformat()
    mk = client.post(f'/api/packages/{package_id}/makeup', json={
        'bookingDate': makeup_day, 'startTime': '15:00',
    }, headers=_customer())
    assert mk.status_code == 201
    mk_pkg = mk.get_json()['data']['package']
    assert mk_pkg['makeupCredits'] == 0 and mk_pkg['makeupSessionsUsed'] == 1
    assert Booking.query.filter_by(package_id=package_id, package_kind='makeup', status='CONFIRMED').count() == 1

    # No-show / late cancel forfeits session without granting makeup credit
    bookings[1].booking_date = date.today() - timedelta(days=1)
    bookings[1].status = 'NO_SHOW'
    db.session.commit()
    after_noshow = client.get(f'/api/packages/{package_id}', headers=_customer()).get_json()['data']
    assert after_noshow['usedDays'] == 1
    assert after_noshow['makeupCredits'] == 0


def test_different_customers_choose_different_schedules_on_same_weekly_plan(client, sample_shop, sample_courses, sample_therapists, weekly_plan):
    sat = _next_weekday(5)
    sun = _next_weekday(6)
    p1 = client.post('/api/packages', json={
        'phoneNumber': PHONE,
        'planId': weekly_plan['planId'],
        'shopId': sample_shop.id,
        'courseId': sample_courses[0].id,
        'fixedWeekday': 5,
        'slotTime': '14:00',
        'startDate': sat.isoformat(),
        'method': 'cash',
    }, headers=_customer(PHONE)).get_json()['data']
    p2 = client.post('/api/packages', json={
        'phoneNumber': '0912345678',
        'planId': weekly_plan['planId'],
        'shopId': sample_shop.id,
        'courseId': sample_courses[0].id,
        'fixedWeekday': 6,
        'slotTime': '16:00',
        'startDate': sun.isoformat(),
        'method': 'cash',
    }, headers=_customer('0912345678')).get_json()['data']
    assert p1['fixedWeekday'] == 5 and p1['slotTime'] == '14:00'
    assert p2['fixedWeekday'] == 6 and p2['slotTime'] == '16:00'


def test_seeded_3_6_12_month_weekly_templates_are_idempotent_and_editable(client):
    from app.services import package_service
    assert package_service.ensure_weekly_seed_plans() == 3
    assert package_service.ensure_weekly_seed_plans() == 0

    plans = [p for p in client.get('/api/packages/plans').get_json()['data'] if p['packageType'] == 'weekly']
    assert {p['name'] for p in plans} == {
        'Weekly Massage Package - 3 Months',
        'Weekly Massage Package - 6 Months',
        'Weekly Massage Package - 12 Months',
    }
    assert sorted((p['durationValue'], p['durationUnit']) for p in plans) == [
        (3, 'months'), (6, 'months'), (12, 'months')
    ]

    # Admin updates price & deactivates 6-month plan; re-seeding must not overwrite edits
    p6 = next(p for p in plans if p['durationValue'] == 6)
    upd = client.patch(f"/api/admin/package-plans/{p6['planId']}", json={'price': 4800000, 'isActive': False}, headers=_admin())
    assert upd.status_code == 200
    assert package_service.ensure_weekly_seed_plans() == 0
    refetched = db.session.get(PackagePlan, p6['planId'])
    assert refetched.price == 4800000 and refetched.is_active is False
