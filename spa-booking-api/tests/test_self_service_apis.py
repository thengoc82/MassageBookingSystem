from datetime import date, datetime, timedelta

from tests.conftest import admin_headers, customer_headers


def test_hold_eligibility_checks_rules_and_ownership(client, sample_shop, sample_courses, sample_therapists):
    headers = customer_headers('0902223344')
    other_headers = customer_headers('0909998877')
    course = sample_courses[0]
    tomorrow = (date.today() + timedelta(days=2)).isoformat()

    plans_resp = client.get('/api/packages/plans')
    assert plans_resp.status_code == 200
    daily_plan = next(p for p in plans_resp.get_json()['data'] if p['packageType'] == 'daily')

    create_resp = client.post('/api/packages', json={
        'phoneNumber': '0902223344',
        'planId': daily_plan['planId'],
        'shopId': sample_shop.id,
        'courseId': course.id,
        'startDate': tomorrow,
        'slotTime': '10:00',
        'method': 'cash',
    }, headers=headers)
    assert create_resp.status_code == 201
    pkg_id = create_resp.get_json()['data']['packageId']

    # Ownership check: another customer gets 404
    assert client.get(f'/api/packages/{pkg_id}/hold-eligibility', headers=other_headers).status_code == 404

    # Unauthenticated / unverified customer cannot purchase a package
    unauth_resp = client.post('/api/packages', json={
        'phoneNumber': '0902223344',
        'planId': daily_plan['planId'],
        'shopId': sample_shop.id,
        'courseId': course.id,
        'startDate': tomorrow,
        'slotTime': '10:00',
        'method': 'cash',
    })
    assert unauth_resp.status_code == 401

    # Pending package is not eligible
    pend_resp = client.get(f'/api/packages/{pkg_id}/hold-eligibility', headers=headers)
    assert pend_resp.status_code == 200
    assert pend_resp.get_json()['data']['eligible'] is False
    assert pend_resp.get_json()['data']['errorCode'] == 'PACKAGE_NOT_ACTIVE'

    # Activate package as admin
    act_resp = client.patch(f'/api/admin/packages/{pkg_id}/confirm', headers=admin_headers())
    assert act_resp.status_code == 200

    # Eligible when active
    ok_resp = client.get(
        f'/api/packages/{pkg_id}/hold-eligibility',
        query_string={'fromDate': (date.today() + timedelta(days=3)).isoformat(), 'days': 5},
        headers=headers,
    )
    assert ok_resp.status_code == 200
    assert ok_resp.get_json()['data']['eligible'] is True

    # Exceeding hold limit is ineligible
    over_resp = client.get(
        f'/api/packages/{pkg_id}/hold-eligibility',
        query_string={'fromDate': (date.today() + timedelta(days=3)).isoformat(), 'days': 90},
        headers=headers,
    )
    assert over_resp.status_code == 200
    assert over_resp.get_json()['data']['eligible'] is False
    assert over_resp.get_json()['data']['errorCode'] == 'HOLD_LIMIT'


def test_public_invoices_and_loyalty_summary(client, sample_shop, sample_courses, sample_therapists):
    phone = '0903334455'
    headers = customer_headers(phone)
    course = sample_courses[0]
    future_date = (datetime.utcnow().date() + timedelta(days=7)).isoformat()

    bk_resp = client.post('/api/bookings', json={
        'shopId': sample_shop.id,
        'phoneNumber': phone,
        'bookingDate': future_date,
        'startTime': '10:00',
        'duration': course.duration,
        'numberOfPeople': 1,
        'courseId': course.id,
        'services': [{'personIndex': 1, 'courseId': course.id}],
        'addOns': [],
        'paymentMethod': 'PAY_AT_COUNTER',
    }, headers=headers)
    assert bk_resp.status_code == 201
    booking_code = bk_resp.get_json()['data']['bookingCode']

    list_resp = client.get('/api/invoices', query_string={'phone': phone}, headers=headers)
    assert list_resp.status_code == 200
    invoices = list_resp.get_json()['data']
    assert len(invoices) == 1
    assert invoices[0]['referenceCode'] == booking_code
    assert invoices[0]['paymentStatus'] == 'unpaid'

    get_resp = client.get(f'/api/invoices/{booking_code}', query_string={'phone': phone}, headers=headers)
    assert get_resp.status_code == 200
    assert get_resp.get_json()['data']['referenceCode'] == booking_code

    missing_resp = client.get('/api/invoices/HD00000000', query_string={'phone': phone}, headers=headers)
    assert missing_resp.status_code == 404

    loy_resp = client.get('/api/loyalty', query_string={'phone': phone}, headers=headers)
    assert loy_resp.status_code == 200
    loy = loy_resp.get_json()['data']
    assert 'totalPointsEarned' in loy
    assert 'totalPointsRedeemed' in loy
    assert loy['maxRedeemPercent'] == 30
    assert len(loy['tiers']) == 4
