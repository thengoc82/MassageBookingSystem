from tests.conftest import admin_headers, customer_headers
from datetime import datetime, timedelta

from app.extensions import db
from app.models import Course
from flask_jwt_extended import create_access_token


def _date():
    return (datetime.now().date() + timedelta(days=7)).isoformat()


def _slots(client, shop_id, course_ids, duration=60, guests=1):
    response = client.get(f'/api/shops/{shop_id}/available-slots', query_string={
        'date': _date(), 'duration': duration, 'numberOfPeople': guests,
        'courseIds': ','.join(str(item) for item in course_ids), 'show_therapists': 'true',
    })
    assert response.status_code == 200, response.get_json()
    return response.get_json()


def _create(client, shop_id, course, *, start='10:00', therapist=None, addon=None):
    choices = [{'courseId': course.id, 'duration': 60, 'price': 6000}]
    payload = {
        'phoneNumber': '0901234567', 'shopId': shop_id, 'bookingDate': _date(),
        'startTime': start, 'duration': 60, 'numberOfPeople': 1,
        'services': [{'personIndex': 1, 'courseId': course.id}],
    }
    if therapist:
        payload.update(therapistPreferenceType='specific', therapistPreferenceValue=therapist.id)
    if addon:
        payload['duration'] += 15
        payload['addOns'] = [{'personIndex': 1, 'courseId': addon.id}]
        choices.append({'courseId': addon.id, 'duration': 15, 'price': 1000})
    payload['selectedCourses'] = choices
    return client.post('/api/bookings', json=payload, headers=admin_headers())


def test_course_capacity_and_specific_staff_are_qualification_filtered(client, sample_shop, sample_courses, sample_therapists):
    course = sample_courses[0]
    sample_therapists[1].qualified_courses.remove(course)
    sample_therapists[2].qualified_courses.remove(course)
    db.session.commit()
    result = _slots(client, sample_shop.id, [course.id])
    slot = next(item for item in result['data'] if item['startTime'] == '10:00')
    assert slot['availableCapacity'] == 1
    assert slot['availableTherapistIds'] == [sample_therapists[0].id]
    assert [item['therapistId'] for item in result['therapists']] == [sample_therapists[0].id]
    rejected = _create(client, sample_shop.id, course, therapist=sample_therapists[1])
    assert rejected.status_code == 422
    assert rejected.get_json()['error']['code'] == 'SLOT_UNAVAILABLE'


def test_addon_qualification_and_duration_restrict_slots(client, sample_shop, sample_courses, sample_therapists):
    addon = Course(shop_id=sample_shop.id, name='Aroma', duration=15, price=1000, course_type='addon')
    db.session.add(addon)
    sample_therapists[0].qualified_courses.append(addon)
    db.session.commit()
    result = _slots(client, sample_shop.id, [sample_courses[0].id, addon.id], duration=75)
    slot = next(item for item in result['data'] if item['startTime'] == '10:00')
    assert slot['availableTherapistIds'] == [sample_therapists[0].id]
    assert slot['endTime'] == '11:15'
    rejected = _create(client, sample_shop.id, sample_courses[0], therapist=sample_therapists[1], addon=addon)
    assert rejected.status_code == 422
    assert _create(client, sample_shop.id, sample_courses[0], therapist=sample_therapists[0], addon=addon).status_code == 201


def test_full_appointment_conflict_and_stale_availability(client, sample_shop, sample_courses, sample_therapists):
    course = sample_courses[0]
    for therapist in sample_therapists[1:]:
        therapist.qualified_courses.remove(course)
    db.session.commit()
    assert next(item for item in _slots(client, sample_shop.id, [course.id])['data'] if item['startTime'] == '10:00')['availableCapacity'] == 1
    assert _create(client, sample_shop.id, course, start='10:30').status_code == 201
    slots = _slots(client, sample_shop.id, [course.id])['data']
    assert next(item for item in slots if item['startTime'] == '10:00')['availableCapacity'] == 0
    assert _create(client, sample_shop.id, course, start='10:00').status_code == 422


def test_group_needs_distinct_qualified_staff(client, sample_shop, sample_courses, sample_therapists):
    course = sample_courses[0]
    sample_therapists[1].qualified_courses.remove(course)
    sample_therapists[2].qualified_courses.remove(course)
    db.session.commit()
    result = _slots(client, sample_shop.id, [course.id], guests=2)
    assert next(item for item in result['data'] if item['startTime'] == '10:00')['availableCapacity'] == 1
    response = client.post('/api/bookings', json={
        'phoneNumber': '0901234567', 'shopId': sample_shop.id, 'bookingDate': _date(),
        'startTime': '10:00', 'duration': 60, 'numberOfPeople': 2,
        'courseId': course.id,
    }, headers=customer_headers('0901234567'))
    assert response.status_code == 422
    assert response.get_json()['error']['code'] == 'INSUFFICIENT_THERAPISTS'


def test_admin_can_assign_courses_and_publish_profile(client, sample_shop, sample_courses, sample_therapists):
    therapist = sample_therapists[0]
    with client.application.app_context():
        token = create_access_token(identity={'role': 'admin', 'type': 'admin', 'user_id': 1})
    response = client.put(
        f'/api/admin/shops/{sample_shop.id}/therapists/{therapist.id}/qualifications',
        headers={'Authorization': f'Bearer {token}'},
        json={'courseIds': [sample_courses[1].id], 'experienceYears': 4, 'specialties': 'Head massage'},
    )
    assert response.status_code == 200
    profile = client.get(f'/api/therapists/{therapist.id}')
    assert profile.status_code == 200
    assert profile.get_json()['data']['courseIds'] == [sample_courses[1].id]
    assert profile.get_json()['data']['experienceYears'] == 4
    assert profile.get_json()['data']['specialties'] == 'Head massage'
    result = _slots(client, sample_shop.id, [sample_courses[0].id])
    assert therapist.id not in [item['therapistId'] for item in result['therapists']]
