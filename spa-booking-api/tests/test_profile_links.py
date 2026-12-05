from tests.conftest import customer_headers
from datetime import datetime, timedelta

import pytest
from flask_jwt_extended import create_access_token

from app.blueprints.public import profile as profile_routes
from app.extensions import db
from app.models import Course, Customer, LoyaltyEntry
from app.services import loyalty_service
from app.utils.booking_clock import booking_now
from app.utils.errors import Unauthorized

A, B, C = '0987654321', '0911222333', '0944555666'


def _customer(phone):
    token = create_access_token(identity={'role': 'customer', 'type': 'customer_access', 'phone': phone})
    return {'Authorization': f'Bearer {token}'}


@pytest.fixture(autouse=True)
def fake_codes(monkeypatch):
    """The real check needs Redis and SMS; here the code 123456 proves any phone."""
    def verify(phone, code):
        if code != '123456':
            raise Unauthorized('Invalid or expired verification code')
        return 'token'
    monkeypatch.setattr(profile_routes, 'verify_code', verify)


@pytest.fixture
def course(sample_shop, sample_therapists):
    course = Course(shop_id=sample_shop.id, name='Premium', duration=60, price=500_000, course_type='main')
    db.session.add(course)
    db.session.flush()
    for therapist in sample_therapists:
        therapist.qualified_courses = list(therapist.qualified_courses) + [course]
    db.session.commit()
    return course


def _link(client, owner, other, code='123456'):
    return client.post('/api/profile/links', json={'phoneNumber': other, 'code': code}, headers=_customer(owner))


def _customer_row(phone):
    customer = Customer.query.filter_by(phone_number=phone).first()
    if customer is None:
        customer = Customer(phone_number=phone)
        db.session.add(customer)
        db.session.commit()
    return customer


def _points(phone, points, spend=0):
    customer = _customer_row(phone)
    now = datetime.utcnow()
    db.session.add(LoyaltyEntry(customer_id=customer.id, kind='earn', reward_points=points, spend=spend,
                                remaining=points, created_at=now, expires_at=now + timedelta(days=300)))
    db.session.commit()
    return customer


def _book(client, shop, course, phone, day=7):
    response = client.post('/api/bookings', json={
        'phoneNumber': phone, 'shopId': shop.id, 'numberOfPeople': 1, 'courseId': course.id,
        'bookingDate': (booking_now().date() + timedelta(days=day)).isoformat(),
        'startTime': '10:00', 'duration': 60}, headers=customer_headers(phone))
    assert response.status_code == 201, response.get_json()
    return response.get_json()['data']['bookingId']


def test_linking_needs_the_right_code(client):
    assert _link(client, A, B, code='000000').status_code == 401
    assert Customer.query.filter_by(phone_number=B).count() == 0


def test_linking_requires_a_verified_customer(client):
    assert client.post('/api/profile/links', json={'phoneNumber': B, 'code': '123456'}).status_code == 401


def test_linked_phones_share_points_and_rank(client):
    _points(A, 300, spend=4_000_000)
    _points(B, 200, spend=7_000_000)
    assert _link(client, A, B).status_code == 201
    for phone in (A, B):
        data = client.get('/api/loyalty', query_string={'phone': phone}, headers=_customer(phone)).get_json()['data']
        assert data['rewardPoints'] == 500
        assert data['spendLast12Months'] == 11_000_000
        assert data['rank'] == 'Silver'  # neither phone alone reached 10 million
    assert loyalty_service.current_tier(_customer_row(A).id)['name'] == 'Silver'


def test_verified_phone_can_read_the_other_phones_profile_and_bookings(client, sample_shop, course, sample_therapists):
    booking_id = _book(client, sample_shop, course, B)
    assert client.get(f'/api/bookings/{booking_id}', headers=_customer(A)).status_code == 404  # not linked yet
    _link(client, A, B)
    assert client.get(f'/api/bookings/{booking_id}', headers=_customer(A)).status_code == 200
    listed = client.get('/api/bookings', query_string={'phone': A}, headers=_customer(A)).get_json()['data']['data']
    assert [row['bookingId'] for row in listed] == [booking_id]
    profile = client.get('/api/profile', query_string={'phone': B}, headers=_customer(B)).get_json()['data']
    assert {p['phoneNumber'] for p in profile['phones']} == {A, B}
    assert [p['phoneNumber'] for p in profile['phones'] if p['isOwner']] == [A]


def test_points_of_one_phone_can_pay_the_other_phones_bill(client, sample_shop, course, sample_therapists):
    _points(B, 500)
    booking_id = _book(client, sample_shop, course, A)
    _link(client, A, B)
    quote = client.get(f'/api/bookings/{booking_id}/payment-quote', query_string={'points': 100},
                       headers=_customer(A)).get_json()['data']
    assert quote['pointsBalance'] == 500 and quote['pointsUsed'] == 100


def test_unlinked_strangers_stay_separate(client, sample_shop, course, sample_therapists):
    _link(client, A, B)
    booking_id = _book(client, sample_shop, course, C)
    assert client.get(f'/api/bookings/{booking_id}', headers=_customer(A)).status_code == 404
    assert client.get('/api/profile', query_string={'phone': C}, headers=_customer(A)).status_code == 403


def test_rejects_self_duplicates_and_phones_in_another_profile(client):
    assert _link(client, A, A).status_code == 400
    assert _link(client, A, B).status_code == 201
    again = _link(client, A, B)
    assert again.status_code == 422 and again.get_json()['error']['code'] == 'ALREADY_LINKED'
    assert _link(client, C, B).get_json()['error']['code'] == 'PHONE_IN_OTHER_PROFILE'
    # A phone that already owns a profile cannot be pulled into another one either.
    assert _link(client, C, A).get_json()['error']['code'] == 'PHONE_IN_OTHER_PROFILE'


def test_a_profile_holds_at_most_five_phones(client):
    for number in ('0900000001', '0900000002', '0900000003', '0900000004'):
        assert _link(client, A, number).status_code == 201
    full = _link(client, A, '0900000005')
    assert full.status_code == 422 and full.get_json()['error']['code'] == 'PROFILE_FULL'


def _admin_headers():
    token = create_access_token(identity={'role': 'admin', 'type': 'admin', 'username': 'boss'})
    return {'Authorization': f'Bearer {token}'}


def _unlink(client, phone):
    return client.delete('/api/admin/profile/links', json={'phoneNumber': phone}, headers=_admin_headers())


def test_admin_unlinks_a_linked_phone(client):
    _link(client, A, B)
    assert _unlink(client, B).status_code == 200
    described = client.get(f'/api/admin/profile?phone={A}', headers=_admin_headers()).get_json()['data']
    assert [p['phoneNumber'] for p in described['phones']] == [A]
    assert Customer.query.filter_by(phone_number=B).first().profile_id is None


def test_admin_unlinking_the_owner_promotes_another_phone(client):
    _link(client, A, B)
    _link(client, A, C)
    assert _unlink(client, A).status_code == 200
    b, c = (Customer.query.filter_by(phone_number=p).first() for p in (B, C))
    assert b.profile_id is None and c.profile_id == b.id
    assert Customer.query.filter_by(phone_number=A).first().profile_id is None


def test_unlink_rejects_unlinked_phone_and_customers(client):
    _customer_row(A)
    assert _unlink(client, A).status_code == 422
    assert client.delete('/api/admin/profile/links', json={'phoneNumber': A}, headers=_customer(A)).status_code == 403
