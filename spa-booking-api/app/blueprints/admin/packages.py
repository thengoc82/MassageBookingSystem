from flask import request
from flask_jwt_extended import get_jwt_identity

from app.blueprints.admin import admin_bp
from app.models.package import MembershipPackage
from app.services import package_service
from app.utils import success_response
from app.utils.decorators import role_required


@admin_bp.route('/packages', methods=['GET'])
@role_required('admin')
def list_packages():
    query = MembershipPackage.query
    status = request.args.get('status')
    if status in ('pending', 'active', 'cancelled'):
        query = query.filter_by(status=status)
    phone = request.args.get('phone')
    if phone:
        query = query.filter_by(phone_number=phone)
    packages = query.order_by(MembershipPackage.id.desc()).limit(200).all()
    return success_response([package_service.serialize(p) for p in packages])


@admin_bp.route('/packages/<int:package_id>/confirm', methods=['PATCH'])
@role_required('admin')
def confirm_package(package_id):
    actor = get_jwt_identity().get('username') or 'admin'
    package = package_service.confirm(package_id, actor)
    return success_response(package_service.serialize(package, detailed=True), message='Package confirmed')
