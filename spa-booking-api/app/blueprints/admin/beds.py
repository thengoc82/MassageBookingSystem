from app.blueprints.admin import admin_bp
from app.extensions import db
from app.models.bed import Bed
from app.models.booking import BookingTherapist
from app.models.shop import Shop
from app.utils import success_response
from app.utils.decorators import role_required
from app.utils.errors import BusinessRuleViolation, ResourceNotFound, ValidationError
from flask import request


@admin_bp.route('/shops/<int:shop_id>/beds', methods=['GET'])
@role_required('admin')
def get_beds(shop_id):
    if not Shop.query.get(shop_id):
        raise ResourceNotFound('Shop')

    beds = Bed.query.filter_by(shop_id=shop_id).order_by(Bed.id).all()
    return success_response([b.to_dict() for b in beds])


@admin_bp.route('/shops/<int:shop_id>/beds', methods=['POST'])
@role_required('admin')
def create_bed(shop_id):
    if not Shop.query.get(shop_id):
        raise ResourceNotFound('Shop')

    data = request.get_json() or {}
    name = (data.get('name') or '').strip()
    if not name:
        raise ValidationError('name is required', field='name')
    if Bed.query.filter_by(shop_id=shop_id, name=name).first():
        raise ValidationError('A bed with this name already exists in the shop', field='name')

    bed = Bed(shop_id=shop_id, name=name)
    db.session.add(bed)
    db.session.commit()

    return success_response(bed.to_dict(), message='Bed created', status_code=201)


@admin_bp.route('/beds/<int:bed_id>', methods=['PATCH'])
@role_required('admin')
def update_bed(bed_id):
    bed = Bed.query.get(bed_id)
    if not bed:
        raise ResourceNotFound('Bed')

    data = request.get_json() or {}

    if 'name' in data:
        name = (data['name'] or '').strip()
        if not name:
            raise ValidationError('name cannot be empty', field='name')
        clash = Bed.query.filter(Bed.shop_id == bed.shop_id, Bed.name == name, Bed.id != bed.id).first()
        if clash:
            raise ValidationError('A bed with this name already exists in the shop', field='name')
        bed.name = name

    if 'status' in data:
        if data['status'] not in ('active', 'inactive'):
            raise ValidationError('status must be active or inactive', field='status')
        bed.status = data['status']

    db.session.commit()
    return success_response(bed.to_dict(), message='Bed updated')


@admin_bp.route('/beds/<int:bed_id>', methods=['DELETE'])
@role_required('admin')
def delete_bed(bed_id):
    bed = Bed.query.get(bed_id)
    if not bed:
        raise ResourceNotFound('Bed')

    if BookingTherapist.query.filter_by(bed_id=bed.id).first():
        raise BusinessRuleViolation('BED_IN_USE', 'Bed has booking history; set it inactive instead')

    db.session.delete(bed)
    db.session.commit()
    return success_response(message='Bed deleted')
