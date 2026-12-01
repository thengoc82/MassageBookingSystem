from datetime import datetime, timedelta

from app.blueprints.public import public_bp
from app.models.shop import Shop
from app.services.bed_service import BedService
from app.services.slot_service import SlotService
from app.utils import success_response
from app.utils.errors import ResourceNotFound, ValidationError
from flask import jsonify, request


def _int_list(raw):
    if not raw:
        return None
    try:
        return [int(part) for part in raw.split(',') if part]
    except ValueError:
        raise ValidationError('therapistIds must be comma-separated IDs')


@public_bp.route('/shops/<int:shop_id>/available-slots', methods=['GET'])
def get_available_slots(shop_id):
    date = request.args.get('date')
    duration = request.args.get('duration', type=int)
    number_of_people = request.args.get('numberOfPeople', type=int)
    start_time = request.args.get('startTime')
    course_ids = request.args.get('courseIds')
    gender = request.args.get('gender')
    show_therapists = request.args.get('show_therapists', '').lower() == 'true'

    if not date:
        raise ValidationError('date is required')

    if not duration:
        raise ValidationError('duration is required')

    if not number_of_people:
        raise ValidationError('numberOfPeople is required')

    result = SlotService.get_available_slots(
        shop_id=shop_id,
        date=date,
        duration=duration,
        number_of_people=number_of_people,
        start_time=start_time,
        course_ids=course_ids,
        gender=gender,
        show_therapists=show_therapists
    )

    if show_therapists:
        return jsonify({
            'success': True,
            'data': result['slots'],
            'therapists': result['therapists'],
            'therapistShifts': result['therapistShifts'],
            'therapistBusy': result['therapistBusy'],
            'beds': result['beds'],
            'bedBusy': result['bedBusy'],
            'message': 'Success'
        }), 200

    return success_response(result)


@public_bp.route('/shops/<int:shop_id>/suggest-slots', methods=['GET'])
def suggest_slots(shop_id):
    date = request.args.get('date')
    start_time = request.args.get('startTime')
    duration = request.args.get('duration', type=int)
    if not date or not start_time or not duration:
        raise ValidationError('date, startTime and duration are required')

    limit = min(max(request.args.get('limit', type=int, default=5), 1), 10)
    search_days = min(max(request.args.get('searchDays', type=int, default=3), 1), 14)

    suggestions = SlotService.suggest_slots(
        shop_id=shop_id,
        date=date,
        start_time=start_time,
        duration=duration,
        number_of_people=request.args.get('numberOfPeople', type=int, default=1),
        gender=request.args.get('gender'),
        therapist_id=request.args.get('therapistId', type=int),
        therapist_ids=_int_list(request.args.get('therapistIds')),
        course_ids=request.args.get('courseIds'),
        limit=limit,
        search_days=search_days,
    )
    return success_response(suggestions)


@public_bp.route('/shops/<int:shop_id>/bed-availability', methods=['GET'])
def bed_availability(shop_id):
    shop = Shop.query.get(shop_id)
    if not shop:
        raise ResourceNotFound('Shop')
    date = request.args.get('date')
    start_time = request.args.get('startTime')
    duration = request.args.get('duration', type=int)
    try:
        day = datetime.strptime(date or '', '%Y-%m-%d').date()
        start = datetime.strptime(start_time or '', '%H:%M').time()
    except ValueError:
        raise ValidationError('date must be YYYY-MM-DD and startTime must be HH:MM')
    if not duration or duration <= 0:
        raise ValidationError('duration is required')

    end = (datetime.combine(day, start) + timedelta(minutes=duration)).time()
    beds = BedService.active_beds(shop_id)
    free_ids = {bed.id for bed in BedService.free_beds(shop_id, day, start, end, beds=beds)}
    return success_response([
        {**bed.to_dict(), 'isAvailable': bed.id in free_ids} for bed in beds
    ])
