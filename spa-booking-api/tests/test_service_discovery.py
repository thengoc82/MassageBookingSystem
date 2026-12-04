from tests.conftest import customer_headers
from datetime import datetime, timedelta

from app.extensions import db
from app.models import Booking, Course, Shop
from seed_dev import COURSE_DEFS, COURSE_DESCRIPTIONS as LEGACY_DESCRIPTIONS, SHOPS as LEGACY_SHOPS, ensure_shop
from seed_vi_demo import COMMON_COURSES, COURSES, COURSE_DESCRIPTIONS, SHOPS, ensure_courses


def test_public_catalog_only_returns_bookable_options(client, sample_shop):
    main = Course(shop_id=sample_shop.id, name='Main', course_type='main')
    main.set_durations([{'duration': 30, 'price': 0}, {'duration': 0, 'price': 5}, {'duration': 60, 'price': -1}])
    addon = Course(shop_id=sample_shop.id, name='Extra', course_type='addon', duration=15, price=100)
    empty = Course(shop_id=sample_shop.id, name='Invalid', course_type='addon', duration=0, price=50)
    inactive = Course(shop_id=sample_shop.id, name='Inactive', course_type='main', duration=30, price=100, status='inactive')
    db.session.add_all([main, addon, empty, inactive])
    db.session.commit()

    response = client.get(f'/api/shops/{sample_shop.id}/courses')
    assert response.status_code == 200
    assert response.json['data'] == [
        {'courseId': main.id, 'courseName': 'Main', 'courseType': 'main', 'durations': [{'duration': 30, 'price': 0}]},
        {'courseId': addon.id, 'courseName': 'Extra', 'courseType': 'addon', 'durations': [{'duration': 15, 'price': 100}]},
    ]
    assert [item['courseId'] for item in client.get(f'/api/shops/{sample_shop.id}/courses?type=addon').json['data']] == [addon.id]
    assert client.get(f'/api/shops/{sample_shop.id}/courses?type=unknown').status_code == 400


def test_closed_shop_has_no_public_catalog(client, sample_shop):
    sample_shop.status = 'Closed'
    db.session.commit()
    assert client.get(f'/api/shops/{sample_shop.id}/courses').status_code == 404


def test_public_catalog_returns_only_authored_description(client, sample_shop):
    described = Course(shop_id=sample_shop.id, name='Described', course_type='main',
                       description='Business-approved service description.')
    described.set_durations([{'duration': 60, 'price': 1000}])
    db.session.add(described)
    db.session.commit()
    catalog = client.get(f'/api/shops/{sample_shop.id}/courses').json['data']
    assert catalog == [{
        'courseId': described.id, 'courseName': 'Described',
        'courseType': 'main', 'durations': [{'duration': 60, 'price': 1000}],
        'description': 'Business-approved service description.',
    }]


def test_vietnamese_seed_describes_every_branch_service_without_duplicate_ids(client, sample_shop):
    assert set(COURSE_DESCRIPTIONS) == set(COURSES)
    branches = [sample_shop]
    for index in (1, 2):
        branch = Shop(name=SHOPS[index]['name'], address=SHOPS[index]['address'],
                      phone_number=SHOPS[index]['phone'], status='Open',
                      open_time=SHOPS[index]['open'], close_time=SHOPS[index]['close'])
        db.session.add(branch)
        branches.append(branch)
    db.session.flush()

    original_ids = {}
    for branch, spec in zip(branches, SHOPS):
        ensure_courses(branch, spec['special_course'])
    db.session.commit()
    for branch, spec in zip(branches, SHOPS):
        expected = {COURSES[key][0] for key in (*COMMON_COURSES, spec['special_course'])}
        catalog = client.get(f'/api/shops/{branch.id}/courses').json['data']
        assert {item['courseName'] for item in catalog} == expected
        assert all(len(item['description']) > 70 for item in catalog)
        assert all(item['description'] == COURSE_DESCRIPTIONS[next(
            key for key, value in COURSES.items() if value[0] == item['courseName'])] for item in catalog)
        original_ids[branch.id] = {item['courseName']: item['courseId'] for item in catalog}

    first = Course.query.filter_by(id=original_ids[sample_shop.id]['Massage toàn thân']).one()
    first.description = 'Mô tả đã được nhân viên cập nhật.'
    db.session.commit()
    for branch, spec in zip(branches, SHOPS):
        ensure_courses(branch, spec['special_course'])
    db.session.commit()
    for branch in branches:
        catalog = client.get(f'/api/shops/{branch.id}/courses').json['data']
        assert {item['courseName']: item['courseId'] for item in catalog} == original_ids[branch.id]
    assert first.description == 'Mô tả đã được nhân viên cập nhật.'


def test_legacy_development_seed_describes_all_existing_service_names(client, app):
    assert {definition['name'] for definition in COURSE_DEFS} == set(LEGACY_DESCRIPTIONS)
    for spec in LEGACY_SHOPS:
        shop = ensure_shop(spec)
        db.session.flush()
        catalog = client.get(f'/api/shops/{shop.id}/courses').json['data']
        bookable_names = {item['courseName'] for item in catalog}
        assert bookable_names == {'Full Body Massage', 'Dry Head Spa', 'Aromatherapy'}
        courses = Course.query.filter_by(shop_id=shop.id).all()
        assert len(courses) == len(COURSE_DEFS)
        assert all(course.description == LEGACY_DESCRIPTIONS[course.name] for course in courses)
        original_ids = {course.name: course.id for course in courses}
        ensure_shop(spec)
        db.session.flush()
        assert {course.name: course.id for course in Course.query.filter_by(shop_id=shop.id)} == original_ids


def test_discovered_main_and_addon_options_create_group_booking(client, sample_shop, sample_therapists):
    main = Course(shop_id=sample_shop.id, name='Main', course_type='main')
    main.set_durations([{'duration': 30, 'price': 3000}])
    addon = Course(shop_id=sample_shop.id, name='Extra', course_type='addon')
    addon.set_durations([{'duration': 15, 'price': 500}])
    db.session.add_all([main, addon])
    db.session.commit()
    for therapist in sample_therapists:
        therapist.qualified_courses.extend([main, addon])
    db.session.commit()

    catalog = client.get(f'/api/shops/{sample_shop.id}/courses').json['data']
    choices = [{'courseId': item['courseId'], **item['durations'][0]} for item in catalog
               if item['courseId'] in (main.id, addon.id)]
    booking_date = (datetime.utcnow().date() + timedelta(days=2)).isoformat()
    response = client.post('/api/bookings', json={
        'shopId': sample_shop.id, 'phoneNumber': '0901234567',
        'bookingDate': booking_date, 'startTime': '10:00', 'duration': 45,
        'numberOfPeople': 2,
        'services': [{'personIndex': index, 'courseId': main.id} for index in (1, 2)],
        'addOns': [{'personIndex': index, 'courseId': addon.id} for index in (1, 2)],
        'selectedCourses': choices,
    }, headers=customer_headers('0901234567'))
    assert response.status_code == 201
    booking = db.session.get(Booking, response.json['data']['bookingId'])
    assert [(item.person_index, item.course_id) for item in booking.services] == [(1, main.id), (2, main.id)]
    assert [(item.person_index, item.course_id) for item in booking.addons] == [(1, addon.id), (2, addon.id)]
