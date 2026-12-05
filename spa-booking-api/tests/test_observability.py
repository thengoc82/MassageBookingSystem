import sqlite3
import asyncio
from datetime import timedelta
from uuid import uuid4

from app.utils.booking_clock import booking_now
from tests.conftest import admin_headers


def test_flask_route_correlates_without_persisting_credentials(client, tmp_path, monkeypatch):
    path = tmp_path / 'trace.sqlite3'
    monkeypatch.setenv('CHATBOT_TELEMETRY_DB_PATH', str(path))
    request_id, operation_id = str(uuid4()), str(uuid4())
    response = client.get('/api/shops', headers={
        'X-Request-ID': request_id,
        'X-Operation-ID': operation_id,
        'Authorization': 'Bearer private-token',
    })
    assert response.headers['X-Request-ID'] == request_id
    with sqlite3.connect(path) as db:
        row = db.execute('SELECT request_id, operation_id, service, kind, name, outcome FROM events').fetchone()
    assert row == (request_id, operation_id, 'flask', 'route', 'GET /api/shops',
                   'ok' if response.status_code < 400 else 'error')
    assert b'private-token' not in path.read_bytes()


def test_confirmed_booking_has_correlated_flask_write_event(
    client, sample_shop, sample_courses, sample_therapists, tmp_path, monkeypatch,
):
    path = tmp_path / 'booking-trace.sqlite3'
    monkeypatch.setenv('CHATBOT_TELEMETRY_DB_PATH', str(path))
    request_id, operation_id = str(uuid4()), str(uuid4())
    response = client.post('/api/bookings', json={
        'phoneNumber': '0901234567',
        'shopId': sample_shop.id,
        'bookingDate': (booking_now().date() + timedelta(days=7)).isoformat(),
        'startTime': '10:00', 'duration': 60, 'numberOfPeople': 1,
        'services': [{'personIndex': 1, 'courseId': sample_courses[0].id}],
        'idempotencyKey': operation_id,
    }, headers={**admin_headers(), 'X-Request-ID': request_id, 'X-Operation-ID': operation_id})
    assert response.status_code == 201
    with sqlite3.connect(path) as db:
        rows = db.execute('SELECT request_id, operation_id, name, outcome FROM events').fetchall()
    assert rows == [(request_id, operation_id, 'POST /api/bookings', 'ok')]
    assert b'0901234567' not in path.read_bytes()


def test_gateway_to_flask_booking_trace(client, sample_shop, sample_courses,
                                       sample_therapists, tmp_path, monkeypatch):
    import httpx
    from chatbot.gateway.client import HTTPClient
    from chatbot.gateway.config import GatewayConfig
    from chatbot.observability.events import record, trace
    from chatbot.observability.tracing import set_operation_id, set_trace_id

    auth_header = admin_headers()['Authorization']

    class FlaskTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request):
            req_headers = dict(request.headers)
            req_headers.setdefault('Authorization', auth_header)
            flask_response = client.open(request.url.path, method=request.method,
                                         data=request.content, headers=req_headers)
            return httpx.Response(flask_response.status_code,
                                  json=flask_response.get_json(), request=request)

    path = tmp_path / 'end-to-end.sqlite3'
    monkeypatch.setenv('CHATBOT_TELEMETRY_DB_PATH', str(path))
    request_id, operation_id = str(uuid4()), str(uuid4())
    gateway = HTTPClient(GatewayConfig(flask_base_url='http://test/api'))
    gateway._client = httpx.AsyncClient(base_url='http://test/api',
                                       transport=FlaskTransport())
    set_trace_id(request_id)
    set_operation_id(operation_id)
    try:
        record('write', 'createBooking', 'in_progress')
        response = asyncio.run(gateway.post('/bookings', json={
            'phoneNumber': '0901234567', 'shopId': sample_shop.id,
            'bookingDate': (booking_now().date() + timedelta(days=7)).isoformat(),
            'startTime': '10:00', 'duration': 60, 'numberOfPeople': 1,
            'services': [{'personIndex': 1, 'courseId': sample_courses[0].id}],
            'idempotencyKey': operation_id,
        }))
        assert response['success'] is True
        record('write', 'booking', 'committed')
        record('request', 'chat', 'ok', 20)
    finally:
        set_trace_id('')
        set_operation_id('')
        asyncio.run(gateway.close())
    events = trace(request_id, str(path))
    assert {'write', 'flask_api', 'route', 'request'} <= {event['kind'] for event in events}
    assert {event['operation_id'] for event in events} == {operation_id}
    assert b'0901234567' not in path.read_bytes()
