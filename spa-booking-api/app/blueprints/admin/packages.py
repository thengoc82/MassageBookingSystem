from flask import request
from flask_jwt_extended import get_jwt_identity

from app.blueprints.admin import admin_bp
from app.models.package import MembershipPackage
from app.models.package_plan import PackagePlan
from app.services import package_service
from app.utils import success_response
from app.utils.decorators import role_required


@admin_bp.route('/packages', methods=['GET'])
@role_required('admin')
def list_packages():
    query = MembershipPackage.query
    status = request.args.get('status')
    if status in ('pending', 'active', 'cancelled', 'expired'):
        query = query.filter_by(status=status)
    phone = request.args.get('phone')
    if phone:
        query = query.filter_by(phone_number=phone)
    plan_id = request.args.get('planId', type=int)
    if plan_id is not None:
        query = query.filter_by(plan_id=plan_id)
    shop_id = request.args.get('shopId', type=int)
    if shop_id is not None:
        query = query.filter_by(shop_id=shop_id)
    package_type = request.args.get('packageType')
    if package_type in ('standard', 'daily', 'weekly'):
        query = query.filter_by(package_type=package_type)
    packages = query.order_by(MembershipPackage.id.desc()).limit(200).all()
    return success_response([package_service.serialize(p) for p in packages])


@admin_bp.route('/packages/<int:package_id>/confirm', methods=['PATCH'])
@role_required('admin')
def confirm_package(package_id):
    actor = get_jwt_identity().get('username') or 'admin'
    package = package_service.confirm(package_id, actor)
    return success_response(package_service.serialize(package, detailed=True), message='Package confirmed')


@admin_bp.route('/package-plans', methods=['GET', 'POST'])
@role_required('admin')
def package_plans_admin():
    if request.method == 'GET':
        return success_response(package_service.all_plans())
    return success_response(package_service.save_plan(request.get_json(silent=True)), status_code=201)


@admin_bp.route('/package-plans/<int:plan_id>', methods=['PATCH'])
@role_required('admin')
def update_package_plan(plan_id):
    return success_response(package_service.save_plan(request.get_json(silent=True), plan_id))


@admin_bp.route('/package-plans/<int:plan_id>/purchases', methods=['GET'])
@role_required('admin')
def package_plan_purchases(plan_id):
    plan = PackagePlan.query.get(plan_id)
    if plan is None:
        from app.utils.errors import ResourceNotFound
        raise ResourceNotFound('Package plan')
    rows = MembershipPackage.query.filter_by(plan_id=plan.id).order_by(MembershipPackage.id.desc()).limit(200).all()
    return success_response([package_service.serialize(p) for p in rows])


@admin_bp.route('/packages/<int:package_id>', methods=['GET', 'PATCH'])
@role_required('admin')
def package_admin_detail(package_id):
    if request.method == 'PATCH':
        package = package_service.update_pending(package_id, request.get_json(silent=True))
    else:
        package = package_service.get(package_id)
    return success_response(package_service.serialize(package, detailed=True))
