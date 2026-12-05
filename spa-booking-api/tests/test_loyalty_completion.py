from tests.conftest import customer_headers
from datetime import timedelta

from flask_jwt_extended import create_access_token

from app.extensions import db
from app.models import Booking, Customer, LoyaltyEntry
from app.services import loyalty_service
from app.utils.booking_clock import booking_now


def _admin():
    token = create_access_token(identity={'role': 'admin', 'type': 'admin', 'user_id': 1, 'username': 'manager'})
    return {'Authorization': f'Bearer {token}'}


def _customer():
    token = create_access_token(identity={'role': 'customer', 'type': 'customer_access', 'phone': '0987654321'})
    return {'Authorization': f'Bearer {token}'}


def test_simulated_payment_earns_once_after_completed_service(client, sample_shop, sample_courses, sample_therapists):
    course = sample_courses[0]
    course.price = 500_000
    course.set_durations([{'duration': 60, 'price': 500_000}])
    db.session.commit()
    response = client.post('/api/bookings', json={
        'phoneNumber': '0987654321', 'shopId': sample_shop.id, 'numberOfPeople': 1,
        'services': [{'personIndex': 1, 'courseId': course.id}],
        'selectedCourses': [{'courseId': course.id, 'duration': 60, 'price': course.price}],
        'bookingDate': (booking_now().date() + timedelta(days=3)).isoformat(),
        'startTime': '10:00', 'duration': 60,
    }, headers=customer_headers('0987654321'))
    assert response.status_code == 201, response.get_json()
    booking_id = response.get_json()['data']['bookingId']
    customer = Customer.query.filter_by(phone_number='0987654321').one()
    assert loyalty_service.point_balance(customer.id) == 0
    before = client.get('/api/loyalty?phone=0987654321', headers=_customer()).get_json()['data']
    assert before['rewardPoints'] == 0 and before['recent'] == []

    paid = client.post(f'/api/bookings/{booking_id}/payment/simulate', json={'outcome': 'success'}, headers=_admin())
    assert paid.status_code == 200, paid.get_json()
    assert loyalty_service.point_balance(customer.id) == 0
    paid_summary = client.get('/api/loyalty?phone=0987654321', headers=_customer()).get_json()['data']
    assert paid_summary['rewardPoints'] == 0 and paid_summary['recent'] == []
    assert client.patch(f'/api/admin/bookings/{booking_id}/checkin', headers=_admin()).status_code == 200
    completed = client.patch(f'/api/admin/bookings/{booking_id}/checkout', headers=_admin())
    assert completed.status_code == 200, completed.get_json()
    assert db.session.get(Booking, booking_id).status == 'COMPLETED'
    assert loyalty_service.point_balance(customer.id) == course.price // 10_000
    assert LoyaltyEntry.query.filter_by(kind='earn').count() == 1
    after = client.get('/api/loyalty?phone=0987654321', headers=_customer()).get_json()['data']
    assert after['rewardPoints'] == 50
    assert after['recent'][0]['kind'] == 'earn' and after['recent'][0]['rewardPoints'] == 50
    replay = client.post(f'/api/bookings/{booking_id}/payment/simulate', json={'outcome': 'success'}, headers=_admin())
    assert replay.status_code == 422
    assert client.patch(f'/api/admin/bookings/{booking_id}/checkout', headers=_admin()).status_code == 422
    assert LoyaltyEntry.query.filter_by(kind='earn').count() == 1


def test_cancelled_or_expired_booking_never_earns(client, sample_shop, sample_courses, sample_therapists):
    course = sample_courses[0]
    course.price = 500_000
    course.set_durations([{'duration': 60, 'price': 500_000}])
    db.session.commit()
    for phone, action in [('0900000011', 'cancel'), ('0900000012', 'expire')]:
        response = client.post('/api/bookings', json={
            'phoneNumber': phone, 'shopId': sample_shop.id, 'numberOfPeople': 1,
            'services': [{'personIndex': 1, 'courseId': course.id}],
            'selectedCourses': [{'courseId': course.id, 'duration': 60, 'price': 500_000}],
            'bookingDate': (booking_now().date() + timedelta(days=3)).isoformat(),
            'startTime': '14:00' if action == 'cancel' else '16:00', 'duration': 60,
        }, headers=customer_headers(phone))
        assert response.status_code == 201, response.get_json()
        booking_id = response.get_json()['data']['bookingId']
        if action == 'cancel':
            assert client.patch(f'/api/admin/bookings/{booking_id}/cancel', headers=_admin()).status_code == 200
        else:
            booking = db.session.get(Booking, booking_id)
            booking.status = 'EXPIRED'
            db.session.commit()
        assert client.post(f'/api/bookings/{booking_id}/payment/simulate', json={'outcome': 'success'}, headers=_admin()).status_code == 422
    assert LoyaltyEntry.query.filter_by(kind='earn').count() == 0
