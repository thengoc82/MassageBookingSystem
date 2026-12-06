from app.blueprints.public import public_bp
from app.services.therapist_service import TherapistService
from app.models.shop import Shop
from app.models.therapist import Therapist
from app.utils import success_response
from app.utils.errors import ResourceNotFound, ValidationError
from flask import request


@public_bp.route('/therapists/<int:therapist_id>', methods=['GET'])
def get_therapist_profile(therapist_id):
    therapist = Therapist.query.filter_by(id=therapist_id, status='active').first()
    if not therapist:
        raise ResourceNotFound('Therapist')
    return success_response({
        **therapist.to_public_dict(),
        'shopId': therapist.shop_id,
        'courseIds': [course.id for course in therapist.qualified_courses if course.status == 'active'],
    })


@public_bp.route('/shops/<int:shop_id>/therapists', methods=['GET'])
def list_shop_therapists(shop_id):
    if not Shop.query.get(shop_id):
        raise ResourceNotFound('Shop')
    therapists = Therapist.query.filter_by(shop_id=shop_id, status='active').order_by(Therapist.id).all()
    return success_response([
        {
            **t.to_public_dict(),
            'courseIds': [course.id for course in t.qualified_courses if course.status == 'active'],
        }
        for t in therapists
    ])


@public_bp.route('/shops/<int:shop_id>/available-therapists', methods=['GET'])
def get_available_therapists(shop_id):
    date = request.args.get('date')
    start_time = request.args.get('startTime')
    duration = request.args.get('duration', type=int, default=60)
    gender = request.args.get('gender')

    if not date:
        raise ValidationError('date is required')

    if not start_time:
        raise ValidationError('startTime is required')

    therapists = TherapistService.get_available_therapists(
        shop_id=shop_id,
        date=date,
        start_time=start_time,
        duration=duration,
        gender=gender
    )

    return success_response(therapists)
