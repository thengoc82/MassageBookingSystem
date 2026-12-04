from datetime import datetime, timedelta

from app.models.booking import Booking, BookingTherapist
from app.models.course import Course
from app.models.shop import Shop
from app.models.therapist import Therapist
from app.models.therapist_shift import TherapistShift
from app.services.bed_service import BedService
from app.services.hold_service import active_occupancy_filter
from app.services.therapist_service import TherapistService
from app.utils.booking_clock import booking_now
from app.utils.errors import ResourceNotFound, ValidationError


class SlotService:
    SLOT_INTERVAL = 15

    @staticmethod
    def get_available_slots(shop_id, date, duration, number_of_people, start_time=None, course_ids=None, gender=None, show_therapists=False, include_booking_details=False, exclude_booking_id=None):
        if type(duration) is not int or duration <= 0:
            raise ValidationError('duration must be a positive integer')
        if type(number_of_people) is not int or number_of_people <= 0:
            raise ValidationError('numberOfPeople must be a positive integer')
        if gender is not None and gender not in ('Male', 'Female'):
            raise ValidationError('gender must be Male or Female')
        if gender and number_of_people != 1:
            raise ValidationError('gender is only available for one guest')
        if course_ids is not None:
            try:
                ids = [int(part) for part in course_ids.split(',')]
            except (AttributeError, TypeError, ValueError):
                raise ValidationError('courseIds must be comma-separated course IDs')
            if not ids or len(set(ids)) != len(ids) or any(item <= 0 for item in ids):
                raise ValidationError('courseIds must contain distinct positive IDs')
            courses = Course.query.filter(Course.id.in_(ids)).all()
            if len(courses) != len(ids) or any(c.shop_id != shop_id or c.status != 'active' for c in courses) or not any(c.course_type == 'main' for c in courses):
                raise ValidationError('Selected courses are unavailable at this shop')
        else:
            ids = []
        try:
            date_obj = datetime.strptime(date, '%Y-%m-%d').date()
            if date_obj.isoformat() != date:
                raise ValueError()
        except (TypeError, ValueError):
            raise ValidationError('date must be YYYY-MM-DD')
        if start_time is not None:
            try:
                start_time_obj = datetime.strptime(start_time, '%H:%M').time()
                if start_time_obj.strftime('%H:%M') != start_time:
                    raise ValueError()
            except (TypeError, ValueError):
                raise ValidationError('startTime must be HH:MM')

        shop = Shop.query.get(shop_id)
        if not shop:
            raise ResourceNotFound('Shop')

        now = booking_now()
        if date_obj < now.date():
            raise ValidationError('Date cannot be in the past')

        all_therapists = None
        if show_therapists:
            all_therapists = Therapist.query.filter_by(
                shop_id=shop_id, status='active'
            ).order_by(Therapist.id).all()
            if gender:
                all_therapists = [t for t in all_therapists if t.gender == gender]
            all_therapists = TherapistService.qualified_for(all_therapists, ids)
            therapist_list = [t.to_public_dict() for t in all_therapists]

        active_beds = BedService.active_beds(shop_id)
        beds_enforced = bool(active_beds)

        slots = []

        open_time = datetime.combine(date_obj, shop.open_time)
        close_time = datetime.combine(date_obj, shop.close_time)

        current_time = open_time
        if start_time is not None:
            requested_time = datetime.combine(date_obj, start_time_obj)
            minutes_after_open = max(0, int((requested_time - open_time).total_seconds() // 60))
            steps = (minutes_after_open + SlotService.SLOT_INTERVAL - 1) // SlotService.SLOT_INTERVAL
            current_time = open_time + timedelta(minutes=steps * SlotService.SLOT_INTERVAL)

        while shop.status == 'Open' and current_time + timedelta(minutes=duration) <= close_time:
            if date_obj == now.date() and current_time.time() <= now.time():
                current_time += timedelta(minutes=SlotService.SLOT_INTERVAL)
                continue
            end_time = current_time + timedelta(minutes=duration)
            st = current_time.time()
            et = end_time.time()

            available_therapists = TherapistService.find_available_therapists(
                shop_id, date_obj, st, et, exclude_booking_id=exclude_booking_id
            )
            available_therapists = TherapistService.qualified_for(available_therapists, ids)
            if gender:
                available_therapists = [t for t in available_therapists if t.gender == gender]

            free_bed_count = None
            if beds_enforced:
                free_bed_count = len(BedService.free_beds(shop_id, date_obj, st, et, beds=active_beds))
                if free_bed_count == 0:
                    available_therapists = []
            available_capacity = len(available_therapists)
            if beds_enforced:
                available_capacity = min(available_capacity, free_bed_count)

            slot = {
                'startTime': current_time.strftime('%H:%M'),
                'endTime': end_time.strftime('%H:%M'),
                'availableCapacity': available_capacity,
            }

            if show_therapists:
                slot['availableTherapistIds'] = [t.id for t in available_therapists]
                slot['availableBedCount'] = free_bed_count

            if available_capacity >= number_of_people or show_therapists:
                slots.append(slot)

            current_time += timedelta(minutes=SlotService.SLOT_INTERVAL)

        if not show_therapists:
            return slots

        result = {'therapists': therapist_list, 'slots': slots}
        result.update(SlotService._day_context(shop_id, date_obj, all_therapists, active_beds, include_booking_details))
        return result

    @staticmethod
    def _day_context(shop_id, date_obj, therapists, beds, include_booking_details):
        """Shifts, bed list and busy intervals so a schedule board can colour every cell.

        Busy intervals carry no customer data; booking details (admin only) add codes and courses.
        """
        therapist_ids = [t.id for t in therapists]
        shifts = {tid: [] for tid in therapist_ids}
        if therapist_ids:
            for shift in TherapistShift.query.filter(
                TherapistShift.therapist_id.in_(therapist_ids),
                TherapistShift.day_of_week == date_obj.strftime('%A'),
                TherapistShift.effective_from <= date_obj,
            ).all():
                shifts[shift.therapist_id].append({
                    'startTime': shift.start_time.strftime('%H:%M'),
                    'endTime': shift.end_time.strftime('%H:%M'),
                })

        occupancy = active_occupancy_filter()
        bookings = Booking.query.filter(
            Booking.shop_id == shop_id,
            Booking.booking_date == date_obj,
            occupancy,
        ).all()
        bt_rows = BookingTherapist.query.join(
            Booking, Booking.id == BookingTherapist.booking_id
        ).filter(
            Booking.shop_id == shop_id,
            Booking.booking_date == date_obj,
            occupancy,
        ).all()
        rows_by_booking = {}
        for row in bt_rows:
            rows_by_booking.setdefault(row.booking_id, []).append(row)

        busy = {tid: [] for tid in therapist_ids}
        bed_busy = {bed.id: [] for bed in beds}
        details = {tid: [] for tid in therapist_ids}

        for booking in bookings:
            interval = {
                'startTime': booking.start_time.strftime('%H:%M'),
                'endTime': booking.end_time.strftime('%H:%M'),
            }
            rows = rows_by_booking.get(booking.id, [])
            bed_by_therapist = {row.therapist_id: row.bed for row in rows}
            occupied = {row.therapist_id for row in rows}
            if booking.therapist_id:
                occupied.add(booking.therapist_id)

            for row in rows:
                if row.bed_id in bed_busy:
                    bed_busy[row.bed_id].append(interval)

            course_name = None
            if include_booking_details:
                services = sorted(booking.services, key=lambda s: s.person_index) if booking.services else []
                course_name = services[0].course.name if services and services[0].course else None

            for tid in occupied & set(therapist_ids):
                busy[tid].append(interval)
                if include_booking_details:
                    bed = bed_by_therapist.get(tid)
                    details[tid].append({
                        'bookingId': booking.id,
                        'bookingCode': booking.booking_code,
                        **interval,
                        'courseName': course_name,
                        'numberOfPeople': booking.number_of_people,
                        'status': booking.status,
                        'bedId': bed.id if bed else None,
                        'bedName': bed.name if bed else None,
                    })

        context = {
            'therapistShifts': shifts,
            'beds': [bed.to_dict() for bed in beds],
            'therapistBusy': busy,
            'bedBusy': bed_busy,
        }
        if include_booking_details:
            context['therapistBookingDetails'] = details
        return context

    @staticmethod
    def suggest_slots(shop_id, date, start_time, duration, number_of_people=1, gender=None,
                      therapist_id=None, course_ids=None, limit=5, search_days=3, therapist_ids=None):
        """Nearest free slots to the requested time, then the same time of day on the next days."""
        try:
            date_obj = datetime.strptime(date, '%Y-%m-%d').date()
            desired = datetime.strptime(start_time, '%H:%M').time()
            if date_obj.isoformat() != date or desired.strftime('%H:%M') != start_time:
                raise ValueError()
        except (TypeError, ValueError):
            raise ValidationError('date must be YYYY-MM-DD and startTime must be HH:MM')
        desired_minutes = desired.hour * 60 + desired.minute
        wanted_ids = list(therapist_ids or ([] if therapist_id is None else [therapist_id]))
        today = booking_now().date()

        suggestions = []
        for offset in range(search_days):
            day = date_obj + timedelta(days=offset)
            if day < today:
                continue
            result = SlotService.get_available_slots(
                shop_id, day.isoformat(), duration, number_of_people,
                course_ids=course_ids, gender=gender, show_therapists=True,
            )
            names = {t['therapistId']: t['name'] for t in result['therapists']}
            candidates = []
            for slot in result['slots']:
                free_ids = slot.get('availableTherapistIds', [])
                if slot['availableCapacity'] < number_of_people:
                    continue
                if any(wanted not in free_ids for wanted in wanted_ids):
                    continue
                hours, minutes = slot['startTime'].split(':')
                distance = abs(int(hours) * 60 + int(minutes) - desired_minutes)
                candidates.append((distance, slot['startTime'], slot, free_ids))

            candidates.sort(key=lambda item: (item[0], item[1]))
            for _, _, slot, free_ids in candidates[:limit - len(suggestions)]:
                suggestions.append({
                    'date': day.isoformat(),
                    'startTime': slot['startTime'],
                    'endTime': slot['endTime'],
                    'availableCapacity': slot['availableCapacity'],
                    'availableTherapists': [
                        {'therapistId': tid, 'name': names[tid]}
                        for tid in free_ids if tid in names and (not wanted_ids or tid in wanted_ids)
                    ],
                })
            if len(suggestions) >= limit:
                break

        return suggestions
