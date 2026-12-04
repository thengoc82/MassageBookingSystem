from tests.conftest import customer_headers
from datetime import date, datetime, time, timedelta

import pytest
from flask_jwt_extended import create_access_token

from app.extensions import db
from app.models import Booking, Customer, Shop, StaffTransfer, Therapist
from app.models.therapist_shift import TherapistShift
from app.services.therapist_service import TherapistService
from app.utils.booking_clock import booking_now


def _admin():
    token = create_access_token(identity={'role': 'admin', 'type': 'admin', 'user_id': 1, 'username': 'manager'})
    return {'Authorization': f'Bearer {token}'}


def _day(offset=3):
    return booking_now().date() + timedelta(days=offset)


@pytest.fixture
def branch_b(sample_courses):
    """A second branch with one therapist who can do the first branch's courses."""
    shop = Shop(name='Second Spa', address='9 Other St', phone_number='0123400000', status='Open',
                open_time=time(8, 0), close_time=time(21, 0))
    db.session.add(shop)
    db.session.flush()
    visitor = Therapist(shop_id=shop.id, name='Visitor', gender='Female', status='active')
    visitor.qualified_courses = sample_courses
    db.session.add(visitor)
    db.session.flush()
    for name in ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'):
        db.session.add(TherapistShift(therapist_id=visitor.id, day_of_week=name, start_time=time(9, 0),
                                      end_time=time(21, 0), effective_from=date(2026, 1, 1)))
    db.session.commit()
    return shop, visitor


def _suggest(client, shop, start='12:00', duration=60, offset=3, course=None):
    params = {'date': _day(offset).isoformat(), 'startTime': start, 'duration': duration}
    if course:
        params['courseId'] = course
    return client.get(f'/api/admin/shops/{shop.id}/staff-transfer-suggestions', query_string=params, headers=_admin())


def _request(client, therapist, shop, start='12:00', duration=60, offset=3):
    return client.post('/api/admin/staff-transfers', headers=_admin(), json={
        'therapistId': therapist.id, 'toShopId': shop.id, 'date': _day(offset).isoformat(),
        'startTime': start, 'duration': duration})


def _decide(client, transfer_id, action):
    return client.patch(f'/api/admin/staff-transfers/{transfer_id}/{action}', headers=_admin())


def _book(client, shop, course, phone, start='12:00'):
    return client.post('/api/bookings', json={
        'phoneNumber': phone, 'shopId': shop.id, 'numberOfPeople': 1, 'courseId': course.id,
        'bookingDate': _day().isoformat(), 'startTime': start, 'duration': 60}, headers=customer_headers(phone))


def _fill_home_branch(client, shop, course):
    for number in ('0900000001', '0900000002', '0900000003'):
        assert _book(client, shop, course, number).status_code == 201


def _free_at(shop, start=time(12, 0), end=time(13, 0), offset=3):
    return {t.id for t in TherapistService.find_available_therapists(shop.id, _day(offset), start, end)}


def test_suggests_free_therapists_from_other_branches(client, sample_shop, sample_therapists, branch_b):
    shop_b, visitor = branch_b
    data = _suggest(client, sample_shop).get_json()['data']
    assert [row['therapistId'] for row in data] == [visitor.id]
    assert data[0]['fromShopName'] == 'Second Spa' and data[0]['travelMinutes'] == 45
    # Nobody from the same branch is ever suggested to that branch.
    assert all(row['fromShopId'] != sample_shop.id for row in data)


def test_a_booking_at_home_inside_the_travel_time_rules_the_therapist_out(client, sample_shop, sample_therapists, branch_b):
    shop_b, visitor = branch_b
    customer = Customer(phone_number='0911000111')
    db.session.add(customer)
    db.session.flush()
    db.session.add(Booking(
        booking_code='BKTEST0001', shop_id=shop_b.id, customer_id=customer.id, phone_number=customer.phone_number,
        booking_date=_day(), start_time=time(13, 15), end_time=time(14, 15), number_of_people=1,
        therapist_id=visitor.id, status='Booked'))
    db.session.commit()
    # The service ends at 13:00 but she needs until 13:45 to get back, so 13:15 is too close.
    assert _suggest(client, sample_shop).get_json()['data'] == []
    assert _suggest(client, sample_shop, start='11:00').get_json()['data'] != []


def test_the_shift_must_cover_the_travel_time(client, sample_shop, sample_therapists, branch_b):
    shop_b, visitor = branch_b
    assert _suggest(client, sample_shop, start='09:15').get_json()['data'] == []  # 08:30 is before her shift
    assert _request(client, visitor, sample_shop, start='09:15').get_json()['error']['code'] == 'NOT_ON_SHIFT'


def test_a_request_holds_the_therapist_at_home_but_does_not_offer_her_yet(client, sample_shop, sample_therapists, branch_b):
    shop_b, visitor = branch_b
    assert visitor.id in _free_at(shop_b)
    response = _request(client, visitor, sample_shop)
    assert response.status_code == 201, response.get_json()
    data = response.get_json()['data']
    assert data['status'] == 'pending' and data['requestedBy'] == 'manager'
    hold = datetime.fromisoformat(data['holdExpiresAt'].rstrip('Z'))
    assert timedelta(minutes=29) < hold - datetime.utcnow() <= timedelta(minutes=30)
    assert visitor.id not in _free_at(shop_b)
    assert visitor.id not in _free_at(sample_shop)
    # Travel time blocks her at home for 45 minutes either side, but not further away.
    assert visitor.id not in _free_at(shop_b, time(13, 15), time(14, 15))
    assert visitor.id in _free_at(shop_b, time(14, 0), time(15, 0))


def test_an_approved_transfer_lets_the_destination_book_the_visitor(client, sample_shop, sample_courses, sample_therapists, branch_b):
    shop_b, visitor = branch_b
    _fill_home_branch(client, sample_shop, sample_courses[0])
    assert _book(client, sample_shop, sample_courses[0], '0900000004').status_code == 422  # nobody left
    transfer_id = _request(client, visitor, sample_shop).get_json()['data']['transferId']
    assert _book(client, sample_shop, sample_courses[0], '0900000004').status_code == 422  # still only held
    approved = _decide(client, transfer_id, 'approve')
    assert approved.status_code == 200 and approved.get_json()['data']['status'] == 'approved'
    booking = _book(client, sample_shop, sample_courses[0], '0900000004')
    assert booking.status_code == 201, booking.get_json()
    assert booking.get_json()['data']['therapistId'] == visitor.id
    # The visitor is not offered outside the lent window.
    assert visitor.id not in _free_at(sample_shop, time(15, 0), time(16, 0))


def test_two_day_assignment_only_covers_its_period_and_keeps_home_branch(client, sample_shop, sample_courses, sample_therapists, branch_b):
    home, visitor = branch_b
    requested = client.post('/api/admin/staff-transfers', headers=_admin(), json={
        'therapistId': visitor.id, 'toShopId': sample_shop.id, 'date': _day(3).isoformat(),
        'endDate': _day(4).isoformat(), 'startTime': '12:00', 'duration': 60,
        'reason': 'Two-day shortage', 'courseId': sample_courses[0].id})
    assert requested.status_code == 201, requested.get_json()
    transfer_id = requested.get_json()['data']['transferId']
    assert visitor.id not in _free_at(sample_shop, offset=4)
    assert _decide(client, transfer_id, 'approve').status_code == 200
    assert visitor.id in _free_at(sample_shop, offset=3)
    assert visitor.id in _free_at(sample_shop, offset=4)
    assert visitor.id not in _free_at(sample_shop, offset=5)
    assert visitor.id in _free_at(home, offset=5)
    assert db.session.get(Therapist, visitor.id).shop_id == home.id
    overlap = _request(client, visitor, sample_shop, offset=4)
    assert overlap.status_code == 422 and overlap.get_json()['error']['code'] == 'ALREADY_TRANSFERRED'
    assert client.get('/api/admin/staff-transfers', headers=_admin()).get_json()['data'][0]['reason'] == 'Two-day shortage'


def test_assignment_checks_second_day_bookings_and_required_skill(client, sample_shop, sample_courses, sample_therapists, branch_b):
    home, visitor = branch_b
    customer = Customer(phone_number='0911000333')
    db.session.add(customer)
    db.session.flush()
    db.session.add(Booking(booking_code='BKTEST0003', shop_id=home.id, customer_id=customer.id,
                           phone_number=customer.phone_number, booking_date=_day(4),
                           start_time=time(12, 0), end_time=time(13, 0), number_of_people=1,
                           therapist_id=visitor.id, status='CONFIRMED'))
    db.session.commit()
    body = {'therapistId': visitor.id, 'toShopId': sample_shop.id, 'date': _day(3).isoformat(),
            'endDate': _day(4).isoformat(), 'startTime': '12:00', 'duration': 60,
            'reason': 'Staff shortage', 'courseId': sample_courses[0].id}
    blocked = client.post('/api/admin/staff-transfers', headers=_admin(), json=body)
    assert blocked.status_code == 422 and blocked.get_json()['error']['code'] == 'THERAPIST_BUSY'
    assert db.session.get(Therapist, visitor.id).shop_id == home.id


def test_assignment_rejects_unqualified_required_service(client, sample_shop, branch_b):
    _, visitor = branch_b
    from app.models import Course
    specialist = Course(shop_id=sample_shop.id, name='Specialist massage', duration=60, price=500000, course_type='main')
    db.session.add(specialist)
    db.session.commit()
    response = client.post('/api/admin/staff-transfers', headers=_admin(), json={
        'therapistId': visitor.id, 'toShopId': sample_shop.id, 'date': _day(3).isoformat(),
        'endDate': _day(4).isoformat(), 'startTime': '12:00', 'duration': 60,
        'reason': 'Need a specialist', 'courseId': specialist.id})
    assert response.status_code == 422 and response.get_json()['error']['code'] == 'NOT_QUALIFIED'


def test_an_expired_hold_frees_the_therapist_again(client, sample_shop, sample_therapists, branch_b):
    shop_b, visitor = branch_b
    transfer_id = _request(client, visitor, sample_shop).get_json()['data']['transferId']
    transfer = db.session.get(StaffTransfer, transfer_id)
    transfer.hold_expires_at = datetime.utcnow() - timedelta(minutes=1)
    db.session.commit()
    assert visitor.id in _free_at(shop_b)
    listed = client.get('/api/admin/staff-transfers', query_string={'status': 'expired'}, headers=_admin()).get_json()['data']
    assert [row['transferId'] for row in listed] == [transfer_id]
    # Still free, so a late approval is fine.
    assert _decide(client, transfer_id, 'approve').status_code == 200


def test_a_late_approval_is_refused_if_the_therapist_got_other_work(client, sample_shop, sample_therapists, branch_b):
    shop_b, visitor = branch_b
    transfer_id = _request(client, visitor, sample_shop).get_json()['data']['transferId']
    db.session.get(StaffTransfer, transfer_id).hold_expires_at = datetime.utcnow() - timedelta(minutes=1)
    customer = Customer(phone_number='0911000222')
    db.session.add(customer)
    db.session.flush()
    db.session.add(Booking(
        booking_code='BKTEST0002', shop_id=shop_b.id, customer_id=customer.id, phone_number=customer.phone_number,
        booking_date=_day(), start_time=time(12, 0), end_time=time(13, 0), number_of_people=1,
        therapist_id=visitor.id, status='Booked'))
    db.session.commit()
    response = _decide(client, transfer_id, 'approve')
    assert response.status_code == 422 and response.get_json()['error']['code'] == 'THERAPIST_BUSY'
    assert db.session.get(StaffTransfer, transfer_id).status == 'pending'


def test_rejecting_releases_the_hold(client, sample_shop, sample_therapists, branch_b):
    shop_b, visitor = branch_b
    transfer_id = _request(client, visitor, sample_shop).get_json()['data']['transferId']
    assert _decide(client, transfer_id, 'reject').get_json()['data']['status'] == 'rejected'
    assert visitor.id in _free_at(shop_b)
    assert _decide(client, transfer_id, 'approve').status_code == 409


def test_an_approved_transfer_in_use_cannot_be_cancelled(client, sample_shop, sample_courses, sample_therapists, branch_b):
    shop_b, visitor = branch_b
    _fill_home_branch(client, sample_shop, sample_courses[0])
    transfer_id = _request(client, visitor, sample_shop).get_json()['data']['transferId']
    _decide(client, transfer_id, 'approve')
    assert _book(client, sample_shop, sample_courses[0], '0900000004').status_code == 201
    response = _decide(client, transfer_id, 'cancel')
    assert response.status_code == 422 and response.get_json()['error']['code'] == 'TRANSFER_IN_USE'


def test_one_therapist_cannot_be_lent_twice_at_overlapping_times(client, sample_shop, sample_therapists, branch_b):
    shop_b, visitor = branch_b
    assert _request(client, visitor, sample_shop).status_code == 201
    again = _request(client, visitor, sample_shop, start='13:30')  # inside the 45 minute return trip
    assert again.status_code == 422 and again.get_json()['error']['code'] == 'ALREADY_TRANSFERRED'


def test_only_staff_manage_transfers_and_inputs_are_checked(client, sample_shop, sample_therapists, branch_b):
    shop_b, visitor = branch_b
    customer = {'Authorization': 'Bearer ' + create_access_token(
        identity={'role': 'customer', 'type': 'customer_access', 'phone': '0987654321'})}
    assert client.get('/api/admin/staff-transfers', headers=customer).status_code in (401, 403)
    assert client.get('/api/admin/staff-transfers').status_code == 401
    past = client.post('/api/admin/staff-transfers', headers=_admin(), json={
        'therapistId': visitor.id, 'toShopId': sample_shop.id, 'date': (booking_now().date() - timedelta(days=1)).isoformat(),
        'startTime': '12:00', 'duration': 60})
    assert past.status_code == 400
    same = _request(client, visitor, shop_b)
    assert same.status_code == 400
