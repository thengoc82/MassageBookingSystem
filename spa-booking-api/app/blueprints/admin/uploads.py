import os
import secrets

from flask import current_app, request, send_from_directory

from app.blueprints.admin import admin_bp
from app.blueprints.public import public_bp
from app.utils import success_response
from app.utils.decorators import role_required
from app.utils.errors import ResourceNotFound, ValidationError

MAX_PHOTO_BYTES = 2 * 1024 * 1024
# Magic bytes decide the type, never the client's file name or content type.
_SIGNATURES = ((b'\xff\xd8\xff', 'jpg'), (b'\x89PNG\r\n\x1a\n', 'png'))


def _folder():
    folder = os.path.join(current_app.instance_path, 'uploads', 'staff')
    os.makedirs(folder, exist_ok=True)
    return folder


def _extension(head):
    for signature, extension in _SIGNATURES:
        if head.startswith(signature):
            return extension
    if head[:4] == b'RIFF' and head[8:12] == b'WEBP':
        return 'webp'
    return None


@admin_bp.route('/uploads/staff-photo', methods=['POST'])
@role_required('admin')
def upload_staff_photo():
    """Store a staff portrait and return the URL to put in the therapist's photoUrl."""
    file = request.files.get('file')
    if file is None:
        raise ValidationError('A photo file is required')
    data = file.read(MAX_PHOTO_BYTES + 1)
    if not data or len(data) > MAX_PHOTO_BYTES:
        raise ValidationError('The photo must be a non-empty image up to 2 MB')
    extension = _extension(data[:16])
    if extension is None:
        raise ValidationError('The photo must be a JPG, PNG or WebP image')
    name = f'{secrets.token_hex(12)}.{extension}'
    with open(os.path.join(_folder(), name), 'wb') as handle:
        handle.write(data)
    return success_response({'photoUrl': f'/api/uploads/staff/{name}'}, message='Photo uploaded', status_code=201)


@public_bp.route('/uploads/staff/<name>', methods=['GET'])
def staff_photo(name):
    if not name.replace('.', '').isalnum() or name.count('.') != 1:
        raise ResourceNotFound('Photo')
    path = os.path.join(_folder(), name)
    if not os.path.isfile(path):
        raise ResourceNotFound('Photo')
    response = send_from_directory(_folder(), name)
    response.headers['Cache-Control'] = 'public, max-age=86400'
    return response
