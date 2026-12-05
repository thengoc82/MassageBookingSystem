from tests.conftest import customer_headers
from datetime import timedelta

from flask_jwt_extended import create_access_token

from app.extensions import db
from app.models import Bed, Booking
from app.utils.booking_clock import booking_now


def _headers():
    token = create_access_token(identity={'role': 'admin', 'type': 'admin', 'user_id': 1})
    return {'Authorization': f'Bearer {token}'}


def test_admin_can_manage_beds(client, sample_shop):
    created = client.post(f'/api/admin/shops/{sample_shop.id}/beds', json={'name': 'Bed A'}, headers=_headers())
    assert created.status_code == 201
    bed_id = created.get_json()['data']['bedId']

    duplicate = client.post(f'/api/admin/shops/{sample_shop.id}/beds', json={'name': 'Bed A'}, headers=_headers())
    assert duplicate.status_code == 400

    renamed = client.patch(f'/api/admin/beds/{bed_id}', json={'name': 'Bed B', 'status': 'inactive'}, headers=_headers())
    assert renamed.get_json()['data'] == {'bedId': bed_id, 'shopId': sample_shop.id, 'name': 'Bed B', 'status': 'inactive'}

    listing = client.get(f'/api/admin/shops/{sample_shop.id}/beds', headers=_headers()).get_json()['data']
    assert [b['name'] for b in listing] == ['Bed B']

    assert client.delete(f'/api/admin/beds/{bed_id}', headers=_headers()).status_code == 200
    assert client.get(f'/api/admin/shops/{sample_shop.id}/beds', headers=_headers()).get_json()['data'] == []


def test_inactive_beds_are_not_counted_and_used_beds_cannot_be_deleted(client, sample_shop, sample_courses, sample_therapists):
    active = Bed(shop_id=sample_shop.id, name='Active')
    inactive = Bed(shop_id=sample_shop.id, name='Inactive', status='inactive')
    db.session.add_all([active, inactive])
    db.session.commit()

    day = (booking_now().date() + timedelta(days=5)).isoformat()
    payload = {
        'phoneNumber': '0987654321', 'shopId': sample_shop.id, 'bookingDate': day, 'startTime': '10:00',
        'duration': 60, 'numberOfPeople': 1, 'courseId': sample_courses[0].id,
    }
    assert client.post('/api/bookings', json=payload, headers=customer_headers()).status_code == 201
    assert client.post('/api/bookings', json={**payload, 'phoneNumber': '0987654322'}, headers=customer_headers('0987654322')).get_json()['error']['code'] == 'NO_BED_AVAILABLE'

    assert Booking.query.count() == 1
    blocked = client.delete(f'/api/admin/beds/{active.id}', headers=_headers())
    assert blocked.status_code == 422
    assert blocked.get_json()['error']['code'] == 'BED_IN_USE'


def test_admin_beds_require_admin_role(client, sample_shop):
    assert client.get(f'/api/admin/shops/{sample_shop.id}/beds').status_code in (401, 422)


def test_admin_updates_staff_profile_fields(client, sample_shop, sample_therapists):
    therapist = sample_therapists[0]
    response = client.patch(f'/api/admin/therapists/{therapist.id}', headers=_headers(), json={
        'photoUrl': '/images/staff/yuki.jpg', 'bio': 'Calm hands.', 'languages': 'Vietnamese, English',
        'specialties': 'Thai, Shiatsu', 'experienceYears': 6, 'employeeCode': 'NV001', 'phoneNumber': '+84901000001',
    })
    assert response.status_code == 200
    data = response.get_json()['data']
    assert data['phoneNumber'] == '0901000001'
    assert data['employeeCode'] == 'NV001'
    assert data['experienceYears'] == 6

    clash = client.patch(f'/api/admin/therapists/{sample_therapists[1].id}', headers=_headers(), json={'employeeCode': 'NV001'})
    assert clash.status_code == 400

    bad_phone = client.patch(f'/api/admin/therapists/{therapist.id}', headers=_headers(), json={'phoneNumber': '12'})
    assert bad_phone.status_code == 400

    listing = client.get(f'/api/admin/shops/{sample_shop.id}/therapists', headers=_headers()).get_json()['data']
    assert next(t for t in listing if t['therapistId'] == therapist.id)['languages'] == 'Vietnamese, English'


def test_shop_image_and_description_are_public(client, sample_shop):
    response = client.patch(f'/api/admin/shops/{sample_shop.id}', headers=_headers(), json={
        'imageUrl': '/images/branch-shinjuku.jpg', 'description': 'Quiet branch.',
    })
    assert response.status_code == 200
    shops = client.get('/api/shops').get_json()['data']
    assert shops[0]['imageUrl'] == '/images/branch-shinjuku.jpg'
    assert shops[0]['description'] == 'Quiet branch.'


def test_admin_can_create_and_update_shop_with_time_strings(client):
    created = client.post('/api/admin/shops', headers=_headers(), json={
        'shopName': 'Tây Ninh',
        'address': '12 Nguyễn Huệ',
        'phoneNumber': '0281111111',
        'openTime': '08:00',
        'closeTime': '21:00',
    })
    assert created.status_code == 201
    shop_id = created.get_json()['data']['shopId']

    updated = client.patch(f'/api/admin/shops/{shop_id}', headers=_headers(), json={
        'openTime': '09:30',
        'closeTime': '22:00',
    })
    assert updated.status_code == 200

    fetched = client.get(f'/api/admin/shops/{shop_id}', headers=_headers())
    assert fetched.status_code == 200
    assert fetched.get_json()['data']['openTime'] == '09:30'
    assert fetched.get_json()['data']['closeTime'] == '22:00'

    invalid = client.post('/api/admin/shops', headers=_headers(), json={
        'shopName': 'Invalid',
        'address': '12 Nguyễn Huệ',
        'phoneNumber': '0281111112',
        'openTime': 'invalid',
    })
    assert invalid.status_code == 400
