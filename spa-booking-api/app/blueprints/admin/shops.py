from datetime import datetime, time

from app.blueprints.admin import admin_bp
from app.extensions import db
from app.models.shop import Shop
from app.utils import paginated_response, success_response
from app.utils.decorators import role_required
from app.utils.errors import ResourceNotFound, ValidationError
from flask import request


def _parse_time(value, field_name):
    """Parse an HH:MM or HH:MM:SS string (or time object) for SQLite Time columns."""
    if isinstance(value, time):
        return value
    if not isinstance(value, str):
        raise ValidationError(f'{field_name} must be in HH:MM format')
    for fmt in ('%H:%M', '%H:%M:%S'):
        try:
            return datetime.strptime(value.strip(), fmt).time()
        except ValueError:
            continue
    raise ValidationError(f'{field_name} must be in HH:MM format')


@admin_bp.route('/shops', methods=['GET'])
@role_required('admin')
def get_shops():
    status = request.args.get('status', 'All')
    page = request.args.get('page', type=int, default=1)
    size = request.args.get('size', type=int, default=20)

    query = Shop.query

    if status != 'All':
        query = query.filter_by(status=status)

    total = query.count()
    shops = query.offset((page - 1) * size).limit(size).all()

    data = [shop.to_dict() for shop in shops]

    return paginated_response(data, page, size, total)

@admin_bp.route('/shops', methods=['POST'])
@role_required('admin')
def create_shop():
    data = request.get_json()

    if not data.get('shopName'):
        raise ValidationError('shopName is required')

    if not data.get('address'):
        raise ValidationError('address is required')

    if not data.get('phoneNumber'):
        raise ValidationError('phoneNumber is required')

    shop = Shop(
        name=data['shopName'],
        address=data['address'],
        phone_number=data['phoneNumber'],
        open_time=_parse_time(data.get('openTime') or '08:00', 'openTime'),
        close_time=_parse_time(data.get('closeTime') or '21:00', 'closeTime'),
        image_url=data.get('imageUrl'),
        description=data.get('description')
    )

    db.session.add(shop)
    db.session.commit()

    return success_response({'shopId': shop.id}, message='Shop created', status_code=201)

@admin_bp.route('/shops/<int:shop_id>', methods=['GET'])
@role_required('admin')
def get_shop(shop_id):
    shop = Shop.query.get(shop_id)

    if not shop:
        raise ResourceNotFound('Shop')

    return success_response(shop.to_dict())

@admin_bp.route('/shops/<int:shop_id>', methods=['PATCH'])
@role_required('admin')
def update_shop(shop_id):
    shop = Shop.query.get(shop_id)

    if not shop:
        raise ResourceNotFound('Shop')

    data = request.get_json()

    if 'shopName' in data:
        shop.name = data['shopName']
    if 'address' in data:
        shop.address = data['address']
    if 'status' in data:
        shop.status = data['status']
    if 'openTime' in data:
        shop.open_time = _parse_time(data['openTime'], 'openTime')
    if 'closeTime' in data:
        shop.close_time = _parse_time(data['closeTime'], 'closeTime')
    if 'imageUrl' in data:
        shop.image_url = data['imageUrl'] or None
    if 'description' in data:
        shop.description = data['description'] or None

    db.session.commit()

    return success_response({'shopId': shop.id}, message='Shop updated')
