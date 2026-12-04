import io

from flask_jwt_extended import create_access_token

PNG = b'\x89PNG\r\n\x1a\n' + b'0' * 64


def _admin():
    token = create_access_token(identity={'role': 'admin', 'type': 'admin', 'user_id': 1, 'username': 'boss'})
    return {'Authorization': f'Bearer {token}'}


def _upload(client, data, name='me.png', headers=None):
    return client.post('/api/admin/uploads/staff-photo', data={'file': (io.BytesIO(data), name)},
                       content_type='multipart/form-data', headers=headers if headers is not None else _admin())


def test_admin_uploads_a_photo_and_it_can_be_fetched(client, tmp_path, monkeypatch):
    monkeypatch.setattr(client.application, 'instance_path', str(tmp_path))
    response = _upload(client, PNG)
    assert response.status_code == 201
    url = response.get_json()['data']['photoUrl']
    assert url.startswith('/api/uploads/staff/') and url.endswith('.png')
    served = client.get(url)
    assert served.status_code == 200 and served.data == PNG


def test_non_images_and_oversize_files_are_rejected(client, tmp_path, monkeypatch):
    monkeypatch.setattr(client.application, 'instance_path', str(tmp_path))
    assert _upload(client, b'<script>alert(1)</script>', 'x.png').status_code == 400
    assert _upload(client, PNG + b'0' * (2 * 1024 * 1024)).status_code == 400


def test_only_admins_upload_and_paths_cannot_escape(client, tmp_path, monkeypatch):
    monkeypatch.setattr(client.application, 'instance_path', str(tmp_path))
    assert _upload(client, PNG, headers={}).status_code == 401
    assert client.get('/api/uploads/staff/..%2Fsecret.png').status_code == 404
