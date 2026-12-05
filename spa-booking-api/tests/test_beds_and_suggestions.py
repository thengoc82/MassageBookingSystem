from tests.conftest import admin_headers, customer_headers
from datetime import timedelta

import pytest
from app.extensions import db
from app.models import Bed
from app.utils.booking_clock import booking_now


def future_date(days=7):
    return (booking_now().date() + timedelta(days=days)).strftime('%Y-%m-%d')


@pytest.fixture
def two_beds(sample_shop):
    beds = [Bed(shop_id=sample_shop.id, name='Bed 1'), Bed(shop_id=sample_shop.id, name='Bed 2')]
    db.session.add_all(beds)
    db.session.commit()
    return beds


def book(client, shop, course, start='10:00', phone='0987654321', people=1, duration=60, **extra):
    payload = {
        'phoneNumber': phone,
        'shopId': shop.id,
        'bookingDate': future_date(),
        'startTime': start,
        'duration': duration,
        'numberOfPeople': people,
        'courseId': course.id,
        **extra,
    }
    return client.post('/api/bookings', json=payload, headers=admin_headers())


def test_beds_limit_capacity_and_error_carries_suggestions(client, sample_shop, sample_courses, sample_therapists, two_beds):
    course = sample_courses[0]

    first = book(client, sample_shop, course, phone='0900000001')
    second = book(client, sample_shop, course, phone='0900000002')
    assert first.status_code == 201 and second.status_code == 201

    beds_used = set()
    for resp in (first, second):
        for assignment in resp.get_json()['data']['therapistAssignments']:
            beds_used.add(assignment['bedName'])
    assert beds_used == {'Bed 1', 'Bed 2'}

    third = book(client, sample_shop, course, phone='0900000003')
    assert third.status_code == 422
    error = third.get_json()['error']
    assert error['code'] == 'NO_BED_AVAILABLE'
    suggestions = error['details']['suggestedSlots']
    assert suggestions
    assert all(not (s['date'] == future_date() and s['startTime'] == '10:00') for s in suggestions)
    assert all(s['availableTherapists'] for s in suggestions)


def test_slot_grid_flags_full_beds_even_when_therapist_is_free(client, sample_shop, sample_courses, sample_therapists, two_beds):
    course = sample_courses[0]
    book(client, sample_shop, course, phone='0900000001')
    book(client, sample_shop, course, phone='0900000002')

    resp = client.get(f'/api/shops/{sample_shop.id}/available-slots', query_string={
        'date': future_date(), 'duration': 60, 'numberOfPeople': 1, 'show_therapists': 'true',
    })
    body = resp.get_json()
    slot = next(s for s in body['data'] if s['startTime'] == '10:00')
    assert slot['availableBedCount'] == 0
    assert slot['availableTherapistIds'] == []
    assert slot['availableCapacity'] == 0
    assert len(body['beds']) == 2
    assert body['therapistShifts']
    busy_counts = [len(v) for v in body['therapistBusy'].values()]
    assert sorted(busy_counts) == [0, 1, 1]
    assert all('bookingCode' not in interval for v in body['therapistBusy'].values() for interval in v)


def test_shop_without_beds_does_not_enforce_bed_limit(client, sample_shop, sample_courses, sample_therapists):
    course = sample_courses[0]
    for i in range(3):
        assert book(client, sample_shop, course, phone=f'090000000{i}').status_code == 201
    fourth = book(client, sample_shop, course, phone='0900000009')
    assert fourth.status_code == 422
    assert fourth.get_json()['error']['code'] == 'SLOT_UNAVAILABLE'


def test_specific_therapist_busy_suggests_alternatives_for_that_therapist(client, sample_shop, sample_courses, sample_therapists):
    course = sample_courses[0]
    therapist = sample_therapists[0]
    prefs = {'therapistPreferenceType': 'specific', 'therapistPreferenceValue': str(therapist.id)}

    assert book(client, sample_shop, course, **prefs).status_code == 201
    clash = book(client, sample_shop, course, start='10:30', phone='0900000002', **prefs)

    assert clash.status_code == 422
    error = clash.get_json()['error']
    assert error['code'] == 'SLOT_UNAVAILABLE'
    suggestions = error['details']['suggestedSlots']
    assert suggestions
    for s in suggestions:
        assert [t['therapistId'] for t in s['availableTherapists']] == [therapist.id]
        assert not (s['date'] == future_date() and '09:15' < s['startTime'] < '11:00')


def test_suggest_slots_endpoint_orders_by_closeness(client, sample_shop, sample_courses, sample_therapists, two_beds):
    course = sample_courses[0]
    book(client, sample_shop, course, phone='0900000001')
    book(client, sample_shop, course, phone='0900000002')

    resp = client.get(f'/api/shops/{sample_shop.id}/suggest-slots', query_string={
        'date': future_date(), 'startTime': '10:00', 'duration': 60, 'numberOfPeople': 1, 'limit': 3,
    })
    assert resp.status_code == 200
    slots = resp.get_json()['data']
    assert len(slots) == 3
    assert slots[0]['startTime'] in ('09:00', '11:00')
    assert all(s['availableCapacity'] >= 1 for s in slots)


def test_suggest_slots_rejects_bad_input(client, sample_shop):
    resp = client.get(f'/api/shops/{sample_shop.id}/suggest-slots', query_string={
        'date': future_date(), 'startTime': '25:99', 'duration': 60,
    })
    assert resp.status_code == 400


def test_cancelled_booking_frees_therapist_and_bed(client, sample_shop, sample_courses, sample_therapists, two_beds):
    course = sample_courses[0]
    first = book(client, sample_shop, course, phone='0900000001')
    book(client, sample_shop, course, phone='0900000002')
    assert book(client, sample_shop, course, phone='0900000003').status_code == 422

    from app.models import Booking
    booking = db.session.get(Booking, first.get_json()['data']['bookingId'])
    booking.status = 'Cancelled'
    db.session.commit()

    assert book(client, sample_shop, course, phone='0900000003').status_code == 201


def test_public_staff_profiles_expose_profile_but_not_contact_details(client, sample_shop, sample_therapists):
    therapist = sample_therapists[0]
    therapist.photo_url = '/images/staff/yuki.jpg'
    therapist.bio = 'Calm and thorough.'
    therapist.languages = 'Vietnamese, English'
    therapist.employee_code = 'NV001'
    therapist.phone_number = '0901000001'
    db.session.commit()

    listing = client.get(f'/api/shops/{sample_shop.id}/therapists').get_json()['data']
    entry = next(t for t in listing if t['therapistId'] == therapist.id)
    assert entry['photoUrl'] == '/images/staff/yuki.jpg'
    assert entry['bio'] == 'Calm and thorough.'
    assert entry['languages'] == 'Vietnamese, English'
    assert 'employeeCode' not in entry and 'phoneNumber' not in entry

    profile = client.get(f'/api/therapists/{therapist.id}').get_json()['data']
    assert profile['photoUrl'] == '/images/staff/yuki.jpg'
    assert 'employeeCode' not in profile and 'phoneNumber' not in profile


def test_group_can_choose_several_therapists_and_the_rest_are_assigned(client, sample_shop, sample_courses, sample_therapists):
    course = sample_courses[0]
    first, second = sample_therapists[0], sample_therapists[1]
    resp = book(client, sample_shop, course, people=3,
                therapistPreferenceType='specific',
                therapistPreferenceValue=[first.id, second.id])
    assert resp.status_code == 201
    ids = [a['therapistId'] for a in resp.get_json()['data']['therapistAssignments']]
    assert ids[:2] == [first.id, second.id]
    assert len(set(ids)) == 3


def test_group_choice_is_validated(client, sample_shop, sample_courses, sample_therapists):
    course = sample_courses[0]
    ids = [t.id for t in sample_therapists]
    too_many = book(client, sample_shop, course, people=2, therapistPreferenceType='specific', therapistPreferenceValue=ids)
    assert too_many.status_code == 400
    duplicate = book(client, sample_shop, course, people=2, therapistPreferenceType='specific', therapistPreferenceValue=[ids[0], ids[0]])
    assert duplicate.status_code == 400
    gender_group = book(client, sample_shop, course, people=2, therapistPreferenceType='gender', therapistPreferenceValue='Female')
    assert gender_group.status_code == 400


def test_busy_group_choice_suggests_times_when_all_chosen_therapists_are_free(client, sample_shop, sample_courses, sample_therapists):
    course = sample_courses[0]
    a, b = sample_therapists[0], sample_therapists[1]
    assert book(client, sample_shop, course, therapistPreferenceType='specific', therapistPreferenceValue=str(a.id)).status_code == 201

    clash = book(client, sample_shop, course, phone='0900000002', people=2,
                 therapistPreferenceType='specific', therapistPreferenceValue=[a.id, b.id])
    assert clash.status_code == 422
    suggestions = clash.get_json()['error']['details']['suggestedSlots']
    assert suggestions
    for s in suggestions:
        free = {t['therapistId'] for t in s['availableTherapists']}
        assert {a.id, b.id} <= free
        assert not (s['date'] == future_date() and '09:00' < s['startTime'] < '11:00')


def test_guest_can_choose_beds_and_busy_ones_are_refused(client, sample_shop, sample_courses, sample_therapists, two_beds):
    course = sample_courses[0]
    second_bed = two_beds[1]

    chosen = book(client, sample_shop, course, phone='0900000001', bedIds=[second_bed.id])
    assert chosen.status_code == 201
    assert chosen.get_json()['data']['therapistAssignments'][0]['bedName'] == 'Bed 2'

    clash = book(client, sample_shop, course, phone='0900000002', bedIds=[second_bed.id])
    assert clash.status_code == 422
    assert clash.get_json()['error']['code'] == 'NO_BED_AVAILABLE'
    assert clash.get_json()['error']['details']['suggestedSlots'] is not None

    other = book(client, sample_shop, course, phone='0900000003')
    assert other.get_json()['data']['therapistAssignments'][0]['bedName'] == 'Bed 1'


def test_chosen_beds_are_validated(client, sample_shop, sample_courses, sample_therapists, two_beds):
    course = sample_courses[0]
    assert book(client, sample_shop, course, bedIds=['x']).status_code == 400
    assert book(client, sample_shop, course, bedIds=[two_beds[0].id, two_beds[1].id]).status_code == 400
    assert book(client, sample_shop, course, bedIds=[9999]).status_code == 400


def test_bed_availability_endpoint_and_bed_count(client, sample_shop, sample_courses, sample_therapists, two_beds):
    book(client, sample_shop, sample_courses[0], bedIds=[two_beds[0].id])
    resp = client.get(f'/api/shops/{sample_shop.id}/bed-availability', query_string={
        'date': future_date(), 'startTime': '10:30', 'duration': 30,
    })
    assert resp.status_code == 200
    beds = {b['name']: b['isAvailable'] for b in resp.get_json()['data']}
    assert beds == {'Bed 1': False, 'Bed 2': True}

    free_after = client.get(f'/api/shops/{sample_shop.id}/bed-availability', query_string={
        'date': future_date(), 'startTime': '12:00', 'duration': 30,
    }).get_json()['data']
    assert all(b['isAvailable'] for b in free_after)

    shop = client.get(f'/api/shops/{sample_shop.id}').get_json()['data']
    assert shop['bedCount'] == 2
    assert client.get(f'/api/shops/{sample_shop.id}/bed-availability', query_string={'date': 'x'}).status_code == 400


def test_suggest_slots_accepts_a_list_of_therapists(client, sample_shop, sample_courses, sample_therapists):
    ids = ','.join(str(t.id) for t in sample_therapists[:2])
    resp = client.get(f'/api/shops/{sample_shop.id}/suggest-slots', query_string={
        'date': future_date(), 'startTime': '10:00', 'duration': 60, 'numberOfPeople': 2, 'therapistIds': ids,
    })
    assert resp.status_code == 200
    assert resp.get_json()['data']
    assert client.get(f'/api/shops/{sample_shop.id}/suggest-slots', query_string={
        'date': future_date(), 'startTime': '10:00', 'duration': 60, 'therapistIds': 'a',
    }).status_code == 400
