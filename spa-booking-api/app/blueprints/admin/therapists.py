from app.blueprints.admin import admin_bp
from app.extensions import db
from app.models.shop import Shop
from app.models.course import Course
from app.models.therapist import Therapist
from app.utils import success_response
from app.utils.decorators import role_required
from app.services.booking_access import canonical_phone
from app.utils.errors import ResourceNotFound, ValidationError
from flask import request


def _admin_dict(t):
    return {
        **t.to_public_dict(),
        'phoneNumber': t.phone_number,
        'employeeCode': t.employee_code,
        'username': t.username,
        'status': t.status,
        'shopId': t.shop_id,
        'courseIds': [course.id for course in t.qualified_courses],
    }


def _apply_profile(therapist, data):
    if 'phoneNumber' in data:
        raw = data['phoneNumber']
        phone = canonical_phone(raw) if raw else None
        if phone and Therapist.query.filter(Therapist.phone_number == phone, Therapist.id != therapist.id).first():
            raise ValidationError('phoneNumber is already in use')
        therapist.phone_number = phone
    if 'employeeCode' in data:
        code = (data['employeeCode'] or '').strip() or None
        if code and Therapist.query.filter(Therapist.employee_code == code, Therapist.id != therapist.id).first():
            raise ValidationError('employeeCode is already in use')
        therapist.employee_code = code
    for key, attribute, limit in (('photoUrl', 'photo_url', 255), ('languages', 'languages', 200), ('specialties', 'specialties', 500)):
        if key in data:
            value = data[key]
            if value is not None and (not isinstance(value, str) or len(value) > limit):
                raise ValidationError(f'{key} must be text up to {limit} characters')
            setattr(therapist, attribute, value or None)
    if 'bio' in data:
        if data['bio'] is not None and not isinstance(data['bio'], str):
            raise ValidationError('bio must be text')
        therapist.bio = data['bio'] or None
    if 'experienceYears' in data:
        years = data['experienceYears']
        if years is not None and (type(years) is not int or years < 0):
            raise ValidationError('experienceYears must be a nonnegative integer')
        therapist.experience_years = years


@admin_bp.route('/shops/<int:shop_id>/therapists', methods=['GET'])
@role_required('admin')
def get_therapists(shop_id):
    gender = request.args.get('gender')
    status = request.args.get('status')

    query = Therapist.query.filter_by(shop_id=shop_id)

    if gender:
        query = query.filter_by(gender=gender)

    if status:
        query = query.filter_by(status=status)

    therapists = query.all()

    return success_response([_admin_dict(t) for t in therapists])

@admin_bp.route('/shops/<int:shop_id>/therapists', methods=['POST'])
@role_required('admin')
def create_therapist(shop_id):
    shop = Shop.query.get(shop_id)
    if not shop:
        raise ResourceNotFound('Shop')

    data = request.get_json()

    if not data.get('name'):
        raise ValidationError('name is required')

    if data.get('gender') not in ['Male', 'Female']:
        raise ValidationError('gender must be Male or Female')

    if not data.get('username'):
        raise ValidationError('username is required')

    if not data.get('password'):
        raise ValidationError('password is required')

    course_ids = data.get('courseIds')
    if course_ids is not None and (not isinstance(course_ids, list) or any(type(value) is not int for value in course_ids)):
        raise ValidationError('courseIds must be an array of integers')
    courses = Course.query.filter_by(shop_id=shop_id, status='active').all()
    if course_ids is not None and (len(set(course_ids)) != len(course_ids) or not set(course_ids).issubset({course.id for course in courses})):
        raise ValidationError('courseIds must refer to active courses at this shop')
    therapist = Therapist(
        shop_id=shop_id,
        name=data['name'],
        gender=data['gender'],
        username=data['username'],
    )
    _apply_profile(therapist, data)
    therapist.qualified_courses = [course for course in courses if course_ids is None or course.id in course_ids]
    therapist.set_password(data['password'])

    db.session.add(therapist)
    db.session.commit()

    return success_response(
        {'therapistId': therapist.id},
        message='Therapist created',
        status_code=201
    )


@admin_bp.route('/therapists/<int:therapist_id>', methods=['PATCH'])
@role_required('admin')
def update_therapist(therapist_id):
    therapist = Therapist.query.get(therapist_id)
    if not therapist:
        raise ResourceNotFound('Therapist')
    data = request.get_json() or {}
    if 'name' in data:
        if not data['name']:
            raise ValidationError('name cannot be empty')
        therapist.name = data['name']
    if 'gender' in data:
        if data['gender'] not in ['Male', 'Female']:
            raise ValidationError('gender must be Male or Female')
        therapist.gender = data['gender']
    if 'status' in data:
        if data['status'] not in ['active', 'inactive']:
            raise ValidationError('status must be active or inactive')
        therapist.status = data['status']
    if data.get('password'):
        therapist.set_password(data['password'])
    _apply_profile(therapist, data)
    db.session.commit()
    return success_response(_admin_dict(therapist), message='Therapist updated')


@admin_bp.route('/shops/<int:shop_id>/therapists/<int:therapist_id>/qualifications', methods=['PUT'])
@role_required('admin')
def update_therapist_qualifications(shop_id, therapist_id):
    therapist = Therapist.query.filter_by(id=therapist_id, shop_id=shop_id).first()
    if not therapist:
        raise ResourceNotFound('Therapist')
    data = request.get_json() or {}
    ids = data.get('courseIds')
    if not isinstance(ids, list) or any(type(value) is not int for value in ids) or len(set(ids)) != len(ids):
        raise ValidationError('courseIds must be an array of distinct integers')
    courses = Course.query.filter_by(shop_id=shop_id, status='active').all()
    if not set(ids).issubset({course.id for course in courses}):
        raise ValidationError('courseIds must refer to active courses at this shop')
    therapist.qualified_courses = [course for course in courses if course.id in ids]
    if 'experienceYears' in data:
        years = data['experienceYears']
        if years is not None and (type(years) is not int or years < 0):
            raise ValidationError('experienceYears must be a nonnegative integer')
        therapist.experience_years = years
    if 'specialties' in data:
        if data['specialties'] is not None and not isinstance(data['specialties'], str):
            raise ValidationError('specialties must be text')
        therapist.specialties = data['specialties']
    db.session.commit()
    return success_response({'therapistId': therapist.id, 'courseIds': ids})


@admin_bp.route('/therapists/<int:therapist_id>/schedule', methods=['GET'])
@role_required('admin')
def get_therapist_schedule(therapist_id):
    from app.services.therapist_service import TherapistService
    from app.utils.errors import ResourceNotFound

    therapist = Therapist.query.get(therapist_id)
    if not therapist:
        raise ResourceNotFound('Therapist')

    date_from = request.args.get('dateFrom')
    date_to = request.args.get('dateTo')

    if not date_from or not date_to:
        raise ValidationError('dateFrom and dateTo are required')

    schedule = TherapistService.get_schedule(therapist_id, date_from, date_to)

    return success_response({
        'therapistId': therapist_id,
        'name': therapist.name,
        'schedule': schedule
    })
