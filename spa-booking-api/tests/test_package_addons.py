import pytest

from app.extensions import db
from app.models import Course, MembershipPackage, Shop
from tests.test_packages import PHONE, _buy, _customer, course  # noqa: F401  (course fixture)


@pytest.fixture
def addons(sample_shop):
    rows = [
        Course(shop_id=sample_shop.id, name='Hot stone', course_type='addon', durations_json='[{"duration": 15, "price": 80000}]'),
        Course(shop_id=sample_shop.id, name='Scalp', course_type='addon', durations_json='[{"duration": 10, "price": 50000}]'),
        Course(shop_id=sample_shop.id, name='Retired', course_type='addon', status='inactive',
               durations_json='[{"duration": 10, "price": 1}]'),
    ]
    db.session.add_all(rows)
    db.session.commit()
    return rows


def _plan(client, days=30):
    return next(p for p in client.get('/api/packages/plans').get_json()['data'] if p['days'] == days)


def _query(shop, course, ids=''):
    return f'shopId={shop.id}&courseId={course.id}&addOnIds={ids}'


def test_lists_only_active_addons_of_the_branch(client, sample_shop, course, addons):
    plan = _plan(client)
    data = client.get(f"/api/packages/plans/{plan['planId']}/addons?{_query(sample_shop, course)}").get_json()['data']
    assert {a['courseName'] for a in data} == {'Hot stone', 'Scalp'}
    assert all({'courseId', 'duration', 'price'} <= set(a) for a in data)


def test_addons_empty_for_addon_used_as_main_or_other_branch(client, sample_shop, course, addons):
    plan = _plan(client)
    other = Shop(name='Other', address='x', phone_number='0900000001', open_time=sample_shop.open_time,
                 close_time=sample_shop.close_time, status='Open')
    db.session.add(other)
    db.session.commit()
    as_main = client.get(f"/api/packages/plans/{plan['planId']}/addons?shopId={sample_shop.id}&courseId={addons[0].id}")
    assert as_main.get_json()['data'] == []
    cross = client.get(f"/api/packages/plans/{plan['planId']}/addons?shopId={other.id}&courseId={course.id}")
    assert cross.get_json()['data'] == []


def test_quote_rejects_ineligible_treatment_even_without_addons(client, sample_shop, course, addons):
    plan = _plan(client)
    response = client.get(f"/api/packages/plans/{plan['planId']}/quote?"
                          f"shopId={sample_shop.id}&courseId={addons[0].id}")
    assert response.status_code == 400


def test_quote_sums_multiple_addons_and_skip(client, sample_shop, course, addons):
    plan = _plan(client)
    both = client.get(f"/api/packages/plans/{plan['planId']}/quote?"
                      f"{_query(sample_shop, course, f'{addons[0].id},{addons[1].id}')}").get_json()['data']
    assert both['basePrice'] == plan['price'] and both['addOnTotal'] == 130_000
    assert both['totalPrice'] == plan['price'] + 130_000 and len(both['addOns']) == 2
    skipped = client.get(f"/api/packages/plans/{plan['planId']}/quote?{_query(sample_shop, course)}").get_json()['data']
    assert skipped['addOns'] == [] and skipped['totalPrice'] == plan['price']


def test_quote_rejects_incompatible_inactive_or_duplicate_addons(client, sample_shop, course, addons):
    plan = _plan(client)
    for ids in (str(addons[2].id), '99999', f'{addons[0].id},{addons[0].id}', str(course.id)):
        response = client.get(f"/api/packages/plans/{plan['planId']}/quote?{_query(sample_shop, course, ids)}")
        assert response.status_code == 400, ids


def test_purchase_persists_addons_and_charges_backend_total(client, sample_shop, course, addons):
    plan = _plan(client)
    response = _buy(client, sample_shop, course, addOnIds=[addons[0].id, addons[1].id])
    assert response.status_code == 201, response.get_json()
    data = response.get_json()['data']
    assert data['price'] == plan['price'] + 130_000 and data['addOnTotal'] == 130_000
    assert [a['courseId'] for a in data['addOns']] == [addons[0].id, addons[1].id]
    assert db.session.get(MembershipPackage, data['packageId']).addon_total == 130_000


def test_purchase_without_addons_unchanged_and_bad_addons_rejected(client, sample_shop, course, addons):
    plan = _plan(client)
    assert _buy(client, sample_shop, course).get_json()['data']['price'] == plan['price']
    rejected = _buy(client, sample_shop, course, addOnIds=[addons[2].id])
    assert rejected.status_code == 400
