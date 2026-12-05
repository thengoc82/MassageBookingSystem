import json
import hashlib
import random
import string
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.models.appointment_hold import AppointmentHold
from app.models.booking import Booking, BookingAddon, BookingTherapist, BookingWriteOperation
from app.models.booking import BookingService as BookingServiceModel
from app.models.course import Course
from app.models.payment_attempt import PaymentAttempt
from app.models.shop import Shop
from app.services.bed_service import BedService
from app.services.booking_access import canonical_phone, create_payment_token
from app.services import package_service, pricing_service
from app.services import payment_service as PaymentService
from app.services.customer_service import CustomerService
from app.services.hold_service import (
    CHECKED_IN_BOOKING_STATUSES,
    CONFIRMED_BOOKING_STATUSES,
    HoldService,
    active_occupancy_filter,
)
from app.services.qr_payment_service import PaymentService as QrPaymentService
from app.services.slot_service import SlotService
from app.services.therapist_service import TherapistService
from app.utils.booking_clock import booking_now
from app.utils.errors import APIError, BusinessRuleViolation, Forbidden, ResourceNotFound, ValidationError


BUSY_CODES = {'SLOT_UNAVAILABLE', 'INSUFFICIENT_THERAPISTS', 'NO_BED_AVAILABLE'}

# Cancelling closer than this to the start is a late cancellation: still allowed, but recorded.
FREE_CANCEL_WINDOW = timedelta(hours=2)
# Repeated late cancellations restrict the customer from booking again.
LATE_CANCEL_LIMIT = 3
LATE_CANCEL_LOOKBACK = timedelta(days=90)


class BookingService:
    @staticmethod
    def _write_key(data, booking_id, action):
        key = data.get('idempotencyKey')
        if key is None:
            return None, None
        if not isinstance(key, str):
            raise ValidationError('idempotencyKey must be a UUID')
        try:
            parsed = UUID(key)
        except ValueError:
            raise ValidationError('idempotencyKey must be a UUID')
        if str(parsed) != key:
            raise ValidationError('idempotencyKey must use canonical UUID format')
        body = {name: value for name, value in data.items() if name != 'idempotencyKey'}
        fingerprint = hashlib.sha256(json.dumps(
            {'bookingId': booking_id, 'action': action, 'body': body},
            sort_keys=True, separators=(',', ':'), ensure_ascii=False,
        ).encode('utf-8')).hexdigest()
        return key, fingerprint

    @staticmethod
    def _existing_write(key, fingerprint):
        if not key:
            return None
        existing = db.session.get(BookingWriteOperation, key)
        if existing and existing.fingerprint != fingerprint:
            raise APIError('IDEMPOTENCY_CONFLICT', 'Operation ID was used for different booking details', 409)
        return existing

    @staticmethod
    def quote_booking(data):
        """Calculate authoritative original price, loyalty rank, discount, and final price."""
        if not isinstance(data, dict):
            raise ValidationError('A JSON booking quote object is required')
        phone_number = data.get('phoneNumber')
        if not isinstance(phone_number, str) or not phone_number.strip():
            raise ValidationError('phoneNumber is required')
        phone_number = canonical_phone(phone_number)

        shop_id = data.get('shopId')
        duration = data.get('duration')
        number_of_people = data.get('numberOfPeople', 1)
        if type(shop_id) is not int or shop_id <= 0:
            raise ValidationError('shopId must be a positive integer')
        if type(duration) is not int or duration <= 0:
            raise ValidationError('duration must be a positive integer')
        if type(number_of_people) is not int or number_of_people <= 0:
            raise ValidationError('numberOfPeople must be a positive integer')

        shop = db.session.get(Shop, shop_id)
        if not shop:
            raise ResourceNotFound('Shop')

        _, _, original_amount = BookingService._validate_course_selection(
            data, shop_id, number_of_people, duration
        )

        from app.services import loyalty_service
        customers = CustomerService.matching_customers(phone_number)
        if customers:
            tier = loyalty_service.current_tier(customers[0].id)
        else:
            tier = loyalty_service.TIERS[0]

        pricing = pricing_service.apply_loyalty_discount(original_amount, tier=tier)
        return {
            **pricing,
            'currency': 'VND',
        }

    @staticmethod
    def create(data, _code_attempt=0, *, commit=True, lock_shop=True, create_initial_attempt=True, hold_expires_at=None):
        if not isinstance(data, dict):
            raise ValidationError('A JSON booking object is required')

        phone_number = data.get('phoneNumber')
        if not isinstance(phone_number, str) or not phone_number.strip():
            raise ValidationError('phoneNumber is required')
        phone_number = canonical_phone(phone_number)

        idempotency_key = data.get('idempotencyKey')
        if idempotency_key is not None:
            if not isinstance(idempotency_key, str):
                raise ValidationError('idempotencyKey must be a UUID')
            try:
                parsed_key = UUID(idempotency_key)
            except (ValueError, AttributeError):
                raise ValidationError('idempotencyKey must be a UUID')
            if str(parsed_key) != idempotency_key:
                raise ValidationError('idempotencyKey must use canonical UUID format')
        fingerprint_data = {key: value for key, value in data.items() if key != 'idempotencyKey'}
        fingerprint_data['phoneNumber'] = phone_number
        fingerprint = hashlib.sha256(json.dumps(
            fingerprint_data, sort_keys=True, separators=(',', ':'), ensure_ascii=False,
        ).encode('utf-8')).hexdigest() if idempotency_key else None

        shop_id = data.get('shopId')
        booking_date_str = data.get('bookingDate')
        start_time_str = data.get('startTime')
        duration = data.get('duration')
        number_of_people = data.get('numberOfPeople', 1)
        legacy_booking = 'services' not in data
        raw_payment_method = data.get('paymentMethod')
        if raw_payment_method is None:
            payment_method = None if legacy_booking else 'QR'
        elif raw_payment_method in ('QR', 'qr'):
            payment_method = 'QR'
        elif raw_payment_method in ('PAY_AT_COUNTER', 'cash'):
            payment_method = 'PAY_AT_COUNTER'
        else:
            raise ValidationError('Unsupported payment method')

        if not all([shop_id, booking_date_str, start_time_str, duration]):
            raise ValidationError('shopId, bookingDate, startTime, and duration are required')
        if type(shop_id) is not int or shop_id <= 0:
            raise ValidationError('shopId must be a positive integer')
        if type(duration) is not int or duration <= 0:
            raise ValidationError('duration must be a positive integer')
        if type(number_of_people) is not int or number_of_people <= 0:
            raise ValidationError('numberOfPeople must be a positive integer')

        try:
            booking_date = datetime.strptime(booking_date_str, '%Y-%m-%d').date()
            start_time = datetime.strptime(start_time_str, '%H:%M').time()
            if booking_date.isoformat() != booking_date_str or start_time.strftime('%H:%M') != start_time_str:
                raise ValueError()
        except (TypeError, ValueError):
            raise ValidationError('bookingDate must be YYYY-MM-DD and startTime must be HH:MM')

        start_datetime = datetime.combine(booking_date, start_time)
        end_datetime = start_datetime + timedelta(minutes=duration)
        end_time = end_datetime.time()

        therapist_preference_type = data.get('therapistPreferenceType')
        therapist_preference_value = data.get('therapistPreferenceValue')
        if therapist_preference_type not in (None, 'no_preference', 'specific', 'gender'):
            raise ValidationError('Invalid therapistPreferenceType')
        if number_of_people > 1 and therapist_preference_type == 'gender':
            raise ValidationError('Therapist gender is only available for one guest')
        specific_ids = []
        if therapist_preference_type == 'specific':
            specific_ids = BookingService._parse_therapist_ids(therapist_preference_value, number_of_people)
        elif therapist_preference_type == 'gender':
            if therapist_preference_value not in ('Male', 'Female'):
                raise ValidationError('Invalid therapist gender')
        elif therapist_preference_value is not None:
            raise ValidationError('therapistPreferenceValue requires a therapist preference')

        bed_ids = BookingService._parse_bed_ids(data.get('bedIds'), number_of_people)

        required_courses = set()
        try:
            # On SQLite, this acquires the write lock before any database read
            # that affects assignment. A competing create waits and rechecks.
            shop = BookingService._lock_shop_for_booking(shop_id) if lock_shop else db.session.get(Shop, shop_id)
            if not shop:
                raise ResourceNotFound('Shop')
            if idempotency_key:
                existing = BookingService._existing_idempotent_booking(idempotency_key, fingerprint)
                if existing:
                    db.session.commit()
                    return existing
            HoldService.expire_stale_holds(shop_id=shop_id, booking_date=booking_date)
            now = booking_now()
            if booking_date < now.date():
                raise ValidationError('bookingDate cannot be in the past')
            if booking_date == now.date() and start_time <= now.time():
                raise ValidationError('startTime must be in the future')
            if (shop.status != 'Open' or start_time < shop.open_time
                    or end_datetime.date() != booking_date or end_time > shop.close_time):
                raise BusinessRuleViolation('SHOP_CLOSED', 'Shop is not open for the requested time')

            service_data, addon_data, total_amount = BookingService._validate_course_selection(
                data, shop_id, number_of_people, duration
            )

            eligibility = CustomerService.check_eligibility(phone_number, lock=True)
            if not eligibility['isEligible']:
                raise BusinessRuleViolation('CUSTOMER_BLOCKED', 'Customer on NG List')
            BookingService._assert_customer_free(phone_number, booking_date, start_time, end_time, number_of_people)

            assigned_therapist = None
            assigned_therapists = []
            available_therapists = TherapistService.find_available_therapists(
                shop_id, booking_date, start_time, end_time
            )
            required_courses = {item['courseId'] for item in service_data + addon_data}
            available_therapists = TherapistService.qualified_for(available_therapists, required_courses)

            if therapist_preference_type == 'specific':
                free_by_id = {t.id: t for t in available_therapists}
                if any(therapist_id not in free_by_id for therapist_id in specific_ids):
                    raise BusinessRuleViolation('SLOT_UNAVAILABLE', 'Requested therapist is no longer available at this time')
                selected_therapists = [free_by_id[therapist_id] for therapist_id in specific_ids]
                missing = number_of_people - len(selected_therapists)
                if missing > 0:
                    others = [t for t in available_therapists if t.id not in specific_ids]
                    if len(others) < missing:
                        raise BusinessRuleViolation('INSUFFICIENT_THERAPISTS',
                            f'Need {number_of_people} therapists, only {len(available_therapists)} available')
                    selected_therapists += BookingService._rank_by_daily_workload(others, booking_date)[:missing]

            elif number_of_people == 1 and therapist_preference_type == 'gender' and therapist_preference_value:
                candidates = [
                    t for t in available_therapists if t.gender == therapist_preference_value
                ]
                if not candidates:
                    raise BusinessRuleViolation('SLOT_UNAVAILABLE', f'No {therapist_preference_value} therapist available at this time')
                selected_therapists = BookingService._rank_by_daily_workload(
                    candidates, booking_date
                )[:1]

            elif number_of_people == 1 and (not therapist_preference_type or therapist_preference_type == 'no_preference'):
                if not available_therapists:
                    raise BusinessRuleViolation('SLOT_UNAVAILABLE', 'No therapist is available at this time')
                selected_therapists = BookingService._rank_by_daily_workload(
                    available_therapists, booking_date
                )[:1]

            else:
                if len(available_therapists) < number_of_people:
                    raise BusinessRuleViolation('INSUFFICIENT_THERAPISTS',
                        f'Need {number_of_people} therapists, only {len(available_therapists)} available')
                selected_therapists = BookingService._rank_by_daily_workload(
                    available_therapists, booking_date
                )[:number_of_people]

            for person_idx, therapist in enumerate(selected_therapists, start=1):
                assigned_therapists.append((person_idx, therapist))
            assigned_therapist = selected_therapists[0]
            beds = BookingService._pick_beds(shop_id, booking_date, start_time, end_time, len(selected_therapists), preferred_ids=bed_ids)

            customer = CustomerService.find_or_create(phone_number)

            booking_code = BookingService._generate_booking_code()

            booking = Booking(
                booking_code=booking_code,
                idempotency_key=idempotency_key,
                idempotency_fingerprint=fingerprint,
                shop_id=shop_id,
                customer_id=customer.id,
                phone_number=phone_number,
                booking_date=booking_date,
                start_time=start_time,
                end_time=end_time,
                number_of_people=number_of_people,
                therapist_id=assigned_therapist.id if assigned_therapist else None,
                status='Booked' if legacy_booking else ('CONFIRMED' if payment_method == 'PAY_AT_COUNTER' else 'PENDING_PAYMENT'),
                total_amount=total_amount,
                currency='VND',
                payment_method=payment_method,
            )

            db.session.add(booking)
            db.session.flush()

            for (person_idx, therapist), bed in zip(assigned_therapists, beds):
                bt = BookingTherapist(
                    booking_id=booking.id,
                    person_index=person_idx,
                    therapist_id=therapist.id,
                    bed_id=bed.id if bed else None,
                )
                db.session.add(bt)

            for service in service_data:
                booking_service = BookingServiceModel(
                    booking_id=booking.id,
                    person_index=service['personIndex'],
                    course_id=service['courseId']
                )
                db.session.add(booking_service)

            for addon in addon_data:
                booking_addon = BookingAddon(
                    booking_id=booking.id,
                    person_index=addon['personIndex'],
                    course_id=addon['courseId']
                )
                db.session.add(booking_addon)

            core_keys = {
                'phoneNumber', 'shopId', 'bookingDate', 'startTime', 'duration',
                'numberOfPeople', 'courseId', 'services', 'addOns',
                'therapistPreferenceType', 'therapistPreferenceValue',
                'idempotencyKey', 'paymentMethod',
                'originalAmount', 'loyaltyRank', 'discountPercent',
                'discountAmount', 'finalAmount', 'totalAmount',
            }
            preferences = {k: v for k, v in data.items() if k not in core_keys and v is not None}
            if preferences:
                booking.preferences_json = json.dumps(preferences, ensure_ascii=False)

            # Snapshot the authoritative original & loyalty-discounted price before creating the payment attempt.
            db.session.flush()
            original_total = pricing_service.total_for_booking(booking)
            pricing = pricing_service.apply_loyalty_discount(original_total, customer_id=customer.id)
            booking.original_amount = pricing['originalAmount']
            booking.loyalty_rank = pricing['loyaltyRank']
            booking.discount_percent = pricing['discountPercent']
            booking.discount_amount = pricing['discountAmount']
            booking.total_amount = pricing['finalAmount']

            hold = None
            payment = None
            if not legacy_booking and payment_method == 'QR':
                hold = HoldService.create_hold(
                    booking,
                    [therapist.id for _, therapist in assigned_therapists],
                    [bed.id if bed else None for bed in beds],
                    expires_at=hold_expires_at,
                )
                if create_initial_attempt:
                    payment = QrPaymentService.create_initial_attempt(booking, hold, booking.total_amount)

            if idempotency_key and not legacy_booking:
                booking.creation_response_json = json.dumps({
                    'bookingId': booking.id,
                    'bookingCode': booking.booking_code,
                    'status': booking.status,
                    'paymentMethod': booking.payment_method,
                    'paymentStatus': PaymentService.payment_status(booking),
                    'originalAmount': booking.original_amount,
                    'loyaltyRank': booking.loyalty_rank,
                    'discountPercent': booking.discount_percent or 0,
                    'discountAmount': booking.discount_amount or 0,
                    'finalAmount': booking.total_amount,
                    'totalAmount': booking.total_amount,
                    'currency': booking.currency,
                    'therapistId': assigned_therapist.id,
                    'therapistName': assigned_therapist.name,
                    'therapistAssignments': [{
                        'personIndex': person_idx,
                        'therapistId': therapist.id,
                        'therapistName': therapist.name,
                        'bedId': bed.id if bed else None,
                        'bedName': bed.name if bed else None,
                    } for (person_idx, therapist), bed in zip(assigned_therapists, beds)],
                    'hold': hold.to_dict() if hold else None,
                    'payment': payment.to_dict() if payment else None,
                    'paymentToken': create_payment_token(booking),
                    'invoiceUrl': f'/bookings/{booking.id}/pay' if payment_method == 'QR' else None,
                }, ensure_ascii=False)

            pos_result = BookingService._call_pos_api(booking)

            if not pos_result['success']:
                raise BusinessRuleViolation('POS_ERROR', pos_result.get('message', 'POS integration failed'))

            if commit:
                db.session.commit()
            else:
                db.session.flush()
            return booking

        except APIError as error:
            if commit:
                db.session.rollback()
            if isinstance(error, BusinessRuleViolation) and error.code in BUSY_CODES:
                error.details = BookingService._busy_details(
                    shop_id, booking_date, start_time, duration, number_of_people,
                    therapist_preference_type, specific_ids if therapist_preference_type == 'specific' else therapist_preference_value, required_courses,
                )
            raise
        except IntegrityError as error:
            if not commit:
                raise
            db.session.rollback()
            constraint = str(error.orig).casefold()
            if idempotency_key and 'idempotency_key' in constraint:
                existing = BookingService._existing_idempotent_booking(idempotency_key, fingerprint)
                if existing:
                    return existing
            if ('booking_code' in constraint and _code_attempt < 8):
                return BookingService.create(data, _code_attempt=_code_attempt + 1)
            raise APIError('BOOKING_CONFLICT', 'Could not allocate a unique booking reference', 409) from error
        except OperationalError as e:
            db.session.rollback()
            if db.engine.dialect.name == 'sqlite' and any(
                marker in str(e.orig).lower() for marker in ('locked', 'busy')
            ):
                raise APIError('BOOKING_CONFLICT', 'Booking capacity is busy; please try again', 409)
            raise BusinessRuleViolation('BOOKING_FAILED', f'Failed to create booking: {str(e)}')
        except Exception as e:
            db.session.rollback()
            raise BusinessRuleViolation('BOOKING_FAILED', f'Failed to create booking: {str(e)}')

    @staticmethod
    def _existing_idempotent_booking(key, fingerprint):
        existing = Booking.query.filter_by(idempotency_key=key).first()
        if existing and existing.idempotency_fingerprint != fingerprint:
            raise APIError('IDEMPOTENCY_CONFLICT', 'This booking request ID was used for different details', 409)
        return existing

    @staticmethod
    def _parse_therapist_ids(value, number_of_people):
        """One id for a single guest, or up to one distinct id per guest for a group."""
        items = value if isinstance(value, list) else [value]
        ids = []
        for item in items:
            if type(item) not in (int, str) or not str(item).isdigit() or int(item) <= 0:
                raise ValidationError('Invalid therapist ID')
            ids.append(int(item))
        if not ids or len(set(ids)) != len(ids):
            raise ValidationError('Therapist IDs must be distinct')
        if len(ids) > number_of_people:
            raise ValidationError('Choose at most one therapist per guest')
        return ids

    @staticmethod
    def _parse_bed_ids(value, number_of_people):
        if value is None:
            return []
        if (not isinstance(value, list) or any(type(item) is not int or item <= 0 for item in value)
                or len(set(value)) != len(value) or len(value) > number_of_people):
            raise ValidationError('bedIds must be distinct bed IDs, at most one per guest')
        return value

    @staticmethod
    def _assert_customer_free(phone_number, booking_date, start_time, end_time, number_of_people,
                              exclude_booking_id=None):
        """One guest cannot be in two places at once.

        The same phone (any +84 / 84 / 0 spelling, any branch) may not hold two overlapping
        single-guest bookings. A group booking is for several people, each with their own
        bed, so it may overlap another booking on the same phone.
        """
        query = Booking.query.filter(
            Booking.phone_number.in_(CustomerService.phone_matches(phone_number)),
            Booking.booking_date == booking_date,
            Booking.status.in_(['Booked', 'CheckedIn', 'PENDING_PAYMENT', 'CONFIRMED', 'CHECKED_IN']),
            Booking.start_time < end_time,
            Booking.end_time > start_time,
        )
        if exclude_booking_id is not None:
            query = query.filter(Booking.id != exclude_booking_id)
        for other in query.all():
            if number_of_people == 1 and other.number_of_people == 1:
                raise BusinessRuleViolation(
                    'CUSTOMER_OVERLAP',
                    'You already have a booking that overlaps this time. '
                    'Choose another time, or book for several guests so each gets a separate bed.',
                    details={'conflictingBookingCode': other.booking_code},
                )

    @staticmethod
    def _pick_beds(shop_id, date, start_time, end_time, count, exclude_booking_id=None, preferred_ids=None):
        """One free bed per guest, honouring chosen beds first; shops without beds do not enforce the limit."""
        active = BedService.active_beds(shop_id)
        if not active:
            if preferred_ids:
                raise ValidationError('This branch has no beds to choose from')
            return [None] * count
        if preferred_ids and not set(preferred_ids) <= {bed.id for bed in active}:
            raise ValidationError('Chosen bed is not available at this branch')
        free = BedService.free_beds(shop_id, date, start_time, end_time, exclude_booking_id, beds=active)
        if len(free) < count:
            raise BusinessRuleViolation('NO_BED_AVAILABLE', f'Need {count} beds, only {len(free)} available')
        free_by_id = {bed.id: bed for bed in free}
        chosen = []
        for bed_id in preferred_ids or []:
            if bed_id not in free_by_id:
                raise BusinessRuleViolation('NO_BED_AVAILABLE', 'The chosen bed is no longer free at this time')
            chosen.append(free_by_id[bed_id])
        chosen += [bed for bed in free if bed.id not in {c.id for c in chosen}][:count - len(chosen)]
        return chosen

    @staticmethod
    def _busy_details(shop_id, booking_date, start_time, duration, number_of_people, pref_type, pref_value, course_ids):
        """Nearest free slots to offer when the requested one is taken; best effort only."""
        try:
            return {'suggestedSlots': SlotService.suggest_slots(
                shop_id,
                booking_date.isoformat(),
                start_time.strftime('%H:%M'),
                duration,
                number_of_people,
                gender=pref_value if pref_type == 'gender' and number_of_people == 1 else None,
                therapist_ids=list(pref_value) if pref_type == 'specific' and isinstance(pref_value, list) else None,
                course_ids=','.join(str(course_id) for course_id in sorted(course_ids)) or None,
            )}
        except Exception:
            return None

    @staticmethod
    def _validate_course_selection(data, shop_id, number_of_people, duration):
        services = data.get('services')
        if not services:
            course_id = data.get('courseId')
            if type(course_id) is not int or course_id <= 0:
                raise ValidationError('courseId or services is required')
            services = [{'personIndex': i, 'courseId': course_id} for i in range(1, number_of_people + 1)]
        addons = data.get('addOns') or []
        if not isinstance(services, list) or not isinstance(addons, list):
            raise ValidationError('services and addOns must be arrays')

        per_person = {i: {'main': [], 'addon': []} for i in range(1, number_of_people + 1)}
        for items, kind in ((services, 'main'), (addons, 'addon')):
            for item in items:
                if not isinstance(item, dict) or type(item.get('personIndex')) is not int or type(item.get('courseId')) is not int:
                    raise ValidationError('Each selected course needs integer personIndex and courseId')
                person_index, course_id = item['personIndex'], item['courseId']
                if person_index not in per_person or course_id <= 0:
                    raise ValidationError('Selected course has an invalid personIndex or courseId')
                if course_id in per_person[person_index][kind]:
                    raise ValidationError('A course cannot be selected twice for one guest')
                per_person[person_index][kind].append(course_id)

        first = per_person[1]
        if not first['main']:
            raise ValidationError('Each guest needs at least one main course')
        if any(selection != first for selection in per_person.values()):
            raise ValidationError('Each guest must have the same courses and add-ons')

        selected_options = data.get('selectedCourses')
        if selected_options is not None and not isinstance(selected_options, list):
            raise ValidationError('selectedCourses must be an array')
        options_by_id = {}
        for option in selected_options or []:
            if not isinstance(option, dict) or type(option.get('courseId')) is not int or type(option.get('duration')) is not int or type(option.get('price')) is not int:
                raise ValidationError('selectedCourses needs integer courseId, duration, and price')
            course_id = option['courseId']
            if course_id in options_by_id or option['duration'] <= 0 or option['price'] < 0:
                raise ValidationError('Invalid selectedCourses option')
            options_by_id[course_id] = option

        selected_ids = first['main'] + first['addon']
        if set(options_by_id) - set(selected_ids):
            raise ValidationError('selectedCourses contains a course not selected for booking')

        total_duration = 0
        per_guest_price = 0
        for kind in ('main', 'addon'):
            for course_id in first[kind]:
                course = db.session.get(Course, course_id)
                if not course:
                    raise ResourceNotFound('Course')
                if course.shop_id != shop_id or course.course_type != kind or course.status != 'active':
                    raise ValidationError('Selected course is unavailable at this shop or has the wrong type')
                catalog_options = course.get_bookable_durations()
                chosen = options_by_id.get(course_id)
                if chosen:
                    if not any(option['duration'] == chosen['duration'] and option['price'] == chosen['price'] for option in catalog_options):
                        raise ValidationError('Selected course duration or price is no longer available')
                    selected_duration = chosen['duration']
                    selected_price = chosen['price']
                elif len(catalog_options) == 1:
                    selected_duration = catalog_options[0]['duration']
                    selected_price = catalog_options[0]['price']
                elif len(selected_ids) == 1 and any(option['duration'] == duration for option in catalog_options):
                    matched = next(option for option in catalog_options if option['duration'] == duration)
                    selected_duration = matched['duration']
                    selected_price = matched['price']
                else:
                    raise ValidationError('selectedCourses is required to identify course durations')
                total_duration += selected_duration
                per_guest_price += selected_price

        if total_duration != duration:
            raise ValidationError('Selected course durations must equal the reserved duration')
        return services, addons, per_guest_price * number_of_people

    @staticmethod
    def _lock_shop_for_booking(shop_id):
        if db.engine.dialect.name == 'sqlite':
            db.session.connection().exec_driver_sql('BEGIN IMMEDIATE')
            return db.session.get(Shop, shop_id)
        # All create requests for a shop use the same row as their lock.
        return Shop.query.filter_by(id=shop_id).with_for_update().first()

    @staticmethod
    def _rank_by_daily_workload(therapists, date, exclude_booking_id=None):
        workload = {therapist.id: 0 for therapist in therapists}
        query = db.session.query(Booking).options(
            selectinload(Booking.booking_therapists)
        ).filter(
            Booking.shop_id == therapists[0].shop_id,
            Booking.booking_date == date,
            active_occupancy_filter(),
        )
        if exclude_booking_id is not None:
            query = query.filter(Booking.id != exclude_booking_id)
        bookings = query.all()
        for booking in bookings:
            minutes = max(0, int((
                datetime.combine(date, booking.end_time)
                - datetime.combine(date, booking.start_time)
            ).total_seconds() // 60))
            assigned_ids = {bt.therapist_id for bt in booking.booking_therapists}
            if booking.therapist_id:
                assigned_ids.add(booking.therapist_id)
            for therapist_id in assigned_ids & workload.keys():
                workload[therapist_id] += minutes
        return sorted(therapists, key=lambda therapist: (workload[therapist.id], therapist.id))

    @staticmethod
    def _call_pos_api(booking):
        return {
            'success': True,
            'posBookingId': f'POS-{booking.booking_code}',
            'message': 'Booking created in POS'
        }

    @staticmethod
    def _generate_booking_code():
        date_str = datetime.utcnow().strftime('%Y%m%d')
        random_str = ''.join(random.choices(string.digits, k=4))
        return f'BK{date_str}{random_str}'

    @staticmethod
    def get_bookings(filters):
        query = Booking.query.options(
            selectinload(Booking.payments),
            selectinload(Booking.services).selectinload(BookingServiceModel.course),
            selectinload(Booking.addons).selectinload(BookingAddon.course),
        )

        if filters.get('shop_id'):
            query = query.filter_by(shop_id=filters['shop_id'])

        if filters.get('phone'):
            from app.services.booking_access import phone_aliases
            from app.services import profile_service
            query = query.filter(Booking.phone_number.in_(
                profile_service.profile_phones(filters['phone']) if filters.get('include_linked')
                else phone_aliases(filters['phone'])))

        if filters.get('status'):
            query = query.filter_by(status=filters['status'])

        if filters.get('date_from'):
            date_from = datetime.strptime(filters['date_from'], '%Y-%m-%d').date()
            query = query.filter(Booking.booking_date >= date_from)

        if filters.get('date_to'):
            date_to = datetime.strptime(filters['date_to'], '%Y-%m-%d').date()
            query = query.filter(Booking.booking_date <= date_to)

        page = filters.get('page', 1)
        size = filters.get('size', 20)

        query = query.order_by(Booking.created_at.desc().nullslast())
        total = query.count()
        bookings = query.offset((page - 1) * size).limit(size).all()

        data = [BookingService._booking_to_dict(b) for b in bookings]

        return {
            'data': data,
            'pagination': {
                'page': page,
                'size': size,
                'total': total,
                'totalPages': (total + size - 1) // size
            }
        }

    @staticmethod
    def get_booking(booking_id):
        booking = Booking.query.get(booking_id)
        if not booking:
            raise ResourceNotFound('Booking')

        return BookingService._booking_to_dict(booking, detailed=True)

    @staticmethod
    def update(booking_id, data):
        if not isinstance(data, dict) or not data:
            raise ValidationError('A nonempty JSON booking update is required')
        key, fingerprint = BookingService._write_key(data, booking_id, 'modify')
        data = {name: value for name, value in data.items() if name != 'idempotencyKey'}
        if not data:
            raise ValidationError('A nonempty JSON booking update is required')
        allowed = {
            'bookingDate', 'startTime', 'duration', 'courseId', 'services',
            'addOns', 'selectedCourses', 'therapistId',
            'therapistPreferenceType', 'therapistPreferenceValue',
        }
        if set(data) - allowed:
            raise ValidationError('Booking update contains unsupported fields')

        try:
            # Use the same shop lock as creation. SQLite must lock before the
            # first read; on other databases the shop and booking rows are locked.
            if db.engine.dialect.name == 'sqlite':
                db.session.connection().exec_driver_sql('BEGIN IMMEDIATE')
                booking = db.session.get(Booking, booking_id)
                shop = db.session.get(Shop, booking.shop_id) if booking else None
            else:
                shop_id = db.session.query(Booking.shop_id).filter_by(id=booking_id).scalar()
                shop = BookingService._lock_shop_for_booking(shop_id) if shop_id else None
                booking = (Booking.query.filter_by(id=booking_id)
                           .with_for_update().populate_existing().first()) if shop else None
            if not booking:
                raise ResourceNotFound('Booking')
            if BookingService._existing_write(key, fingerprint):
                db.session.rollback()
                return db.session.get(Booking, booking_id)
            if booking.status not in CONFIRMED_BOOKING_STATUSES:
                raise BusinessRuleViolation('INVALID_MODIFY_STATUS', 'Only confirmed bookings can be modified')

            try:
                booking_date = (datetime.strptime(data['bookingDate'], '%Y-%m-%d').date()
                                if 'bookingDate' in data else booking.booking_date)
                start_time = (datetime.strptime(data['startTime'], '%H:%M').time()
                              if 'startTime' in data else booking.start_time)
                if ('bookingDate' in data and booking_date.isoformat() != data['bookingDate']) or (
                    'startTime' in data and start_time.strftime('%H:%M') != data['startTime']
                ):
                    raise ValueError()
            except (TypeError, ValueError):
                raise ValidationError('bookingDate must be YYYY-MM-DD and startTime must be HH:MM')
            now = booking_now()
            if booking_date < now.date():
                raise ValidationError('bookingDate cannot be in the past')
            if booking_date == now.date() and start_time <= now.time():
                raise ValidationError('startTime must be in the future')

            saved_duration = int((
                datetime.combine(booking.booking_date, booking.end_time)
                - datetime.combine(booking.booking_date, booking.start_time)
            ).total_seconds() // 60)
            duration = data.get('duration', saved_duration)
            if type(duration) is not int or duration <= 0:
                raise ValidationError('duration must be a positive integer')
            try:
                end_datetime = datetime.combine(booking_date, start_time) + timedelta(minutes=duration)
            except OverflowError:
                raise ValidationError('duration or bookingDate is out of range')
            end_time = end_datetime.time()
            if (not shop or shop.status != 'Open' or start_time < shop.open_time
                    or end_datetime.date() != booking_date or end_time > shop.close_time):
                raise BusinessRuleViolation('SHOP_CLOSED', 'Shop is not open for the requested time')

            try:
                preferences = json.loads(booking.preferences_json) if booking.preferences_json else {}
            except (TypeError, json.JSONDecodeError):
                preferences = {}
            if not isinstance(preferences, dict):
                preferences = {}
            services = ([{'personIndex': s.person_index, 'courseId': s.course_id}
                         for s in sorted(booking.services, key=lambda item: item.id)])
            addons = ([{'personIndex': a.person_index, 'courseId': a.course_id}
                       for a in sorted(booking.addons, key=lambda item: item.id)])
            selection = {
                'services': data.get('services', services),
                'addOns': data.get('addOns', addons),
            }
            if 'courseId' in data and 'services' not in data:
                selection['services'] = None
                selection['courseId'] = data['courseId']
            if 'selectedCourses' in data:
                selection['selectedCourses'] = data['selectedCourses']
            elif 'selectedCourses' in preferences:
                # Keep saved options for retained courses, not removed ones.
                selected_ids = {item.get('courseId') for items in
                                (selection['services'] or [], selection['addOns'] or [])
                                for item in items if isinstance(item, dict)}
                saved_options = preferences['selectedCourses']
                if isinstance(saved_options, list):
                    selection['selectedCourses'] = [option for option in saved_options
                        if isinstance(option, dict) and option.get('courseId') in selected_ids]
            HoldService.expire_stale_holds(shop_id=booking.shop_id, booking_date=booking_date)
            service_data, addon_data, total_amount = BookingService._validate_course_selection(
                selection, booking.shop_id, booking.number_of_people, duration
            )

            preference_type = data.get('therapistPreferenceType')
            preference_value = data.get('therapistPreferenceValue')
            if 'therapistId' in data:
                if 'therapistPreferenceType' in data or 'therapistPreferenceValue' in data:
                    raise ValidationError('Use either therapistId or therapist preference fields')
                preference_type = 'specific' if data['therapistId'] is not None else 'no_preference'
                preference_value = data['therapistId']
            if preference_type not in (None, 'specific', 'gender', 'no_preference'):
                raise ValidationError('Invalid therapistPreferenceType')
            if booking.number_of_people > 1 and preference_type in ('specific', 'gender'):
                raise ValidationError('Therapist preferences are only available for one guest')
            if preference_type == 'specific':
                if (type(preference_value) not in (int, str)
                        or not str(preference_value).isdigit() or int(preference_value) <= 0):
                    raise ValidationError('Invalid therapist ID')
                preference_value = int(preference_value)
            elif preference_type == 'gender':
                if preference_value not in ('Male', 'Female'):
                    raise ValidationError('Invalid therapist gender')
            elif preference_value is not None:
                raise ValidationError('therapistPreferenceValue requires a therapist preference')

            BookingService._assert_customer_free(
                booking.phone_number, booking_date, start_time, end_time,
                booking.number_of_people, exclude_booking_id=booking.id,
            )
            available = TherapistService.find_available_therapists(
                booking.shop_id, booking_date, start_time, end_time,
                exclude_booking_id=booking.id,
            )
            required_courses = {item['courseId'] for item in service_data + addon_data}
            available = TherapistService.qualified_for(available, required_courses)
            available_by_id = {therapist.id: therapist for therapist in available}
            if preference_type == 'specific':
                chosen = [available_by_id[preference_value]] if preference_value in available_by_id else []
            elif preference_type == 'gender':
                candidates = [t for t in available if t.gender == preference_value]
                chosen = (BookingService._rank_by_daily_workload(
                    candidates, booking_date, booking.id)[:1] if candidates else [])
            else:
                # Keep valid assignments stable. Replacements use Task 2's
                # distinct, least-loaded ordering.
                assigned_ids = [bt.therapist_id for bt in
                                sorted(booking.booking_therapists, key=lambda bt: bt.person_index)]
                if not assigned_ids and booking.number_of_people == 1 and booking.therapist_id:
                    assigned_ids = [booking.therapist_id]
                if (len(assigned_ids) == booking.number_of_people
                        and len(set(assigned_ids)) == booking.number_of_people
                        and all(tid in available_by_id for tid in assigned_ids)):
                    chosen = [available_by_id[tid] for tid in assigned_ids]
                else:
                    chosen = (BookingService._rank_by_daily_workload(
                        available, booking_date, booking.id)[:booking.number_of_people]
                        if available else [])
            if len(chosen) < booking.number_of_people:
                if booking.number_of_people > 1:
                    raise BusinessRuleViolation('INSUFFICIENT_THERAPISTS',
                        f'Need {booking.number_of_people} therapists, only {len(available)} available')
                raise BusinessRuleViolation('SLOT_UNAVAILABLE',
                    'Requested therapist is no longer available at this time')

            beds = BookingService._pick_beds(
                booking.shop_id, booking_date, start_time, end_time, len(chosen), exclude_booking_id=booking.id
            )

            booking.booking_date = booking_date
            booking.start_time = start_time
            booking.end_time = end_time
            booking.therapist_id = chosen[0].id
            if 'services' in data or 'courseId' in data:
                booking.services = [BookingServiceModel(person_index=s['personIndex'], course_id=s['courseId'])
                                    for s in service_data]
            if 'addOns' in data:
                booking.addons = [BookingAddon(person_index=a['personIndex'], course_id=a['courseId'])
                                  for a in addon_data]
            existing_assignments = {bt.person_index: bt for bt in booking.booking_therapists}
            for (person_index, therapist), bed in zip(enumerate(chosen, start=1), beds):
                assignment = existing_assignments.pop(person_index, None)
                if assignment:
                    assignment.therapist_id = therapist.id
                    assignment.bed_id = bed.id if bed else None
                else:
                    booking.booking_therapists.append(BookingTherapist(
                        person_index=person_index, therapist_id=therapist.id,
                        bed_id=bed.id if bed else None,
                    ))
            for assignment in existing_assignments.values():
                booking.booking_therapists.remove(assignment)
            if 'selectedCourses' in data or 'services' in data or 'courseId' in data or 'addOns' in data:
                if 'selectedCourses' in selection:
                    preferences['selectedCourses'] = selection['selectedCourses']
                else:
                    preferences.pop('selectedCourses', None)
                booking.preferences_json = json.dumps(preferences, ensure_ascii=False) if preferences else None

            new_original = pricing_service.total_for_booking(booking)
            pricing = pricing_service.apply_loyalty_discount(new_original, customer_id=booking.customer_id)
            new_total = pricing['finalAmount']
            old_total = booking.total_amount
            if old_total is not None and new_total != old_total:
                for payment in booking.payments:
                    if payment.status == 'paid' and payment.confirmed_by != 'simulated_qr':
                        raise BusinessRuleViolation(
                            'PAID_BOOKING_LOCKED',
                            'This booking is already paid, so its services cannot change the price')
                    if payment.status == 'paid' and payment.confirmed_by == 'simulated_qr':
                        payment.subtotal = pricing['originalAmount']
                        payment.tier_name = pricing['loyaltyRank']
                        payment.tier_discount = pricing['discountAmount']
                        payment.amount = new_total
                    if payment.status == 'pending':
                        payment.status = 'cancelled'  # its price snapshot is out of date
            booking.original_amount = pricing['originalAmount']
            booking.loyalty_rank = pricing['loyaltyRank']
            booking.discount_percent = pricing['discountPercent']
            booking.discount_amount = pricing['discountAmount']
            booking.total_amount = new_total

            if key:
                db.session.add(BookingWriteOperation(
                    operation_id=key, booking_id=booking.id, action='modify',
                    fingerprint=fingerprint,
                    response_json=json.dumps({'bookingId': booking.id, 'status': booking.status}),
                ))
            db.session.commit()
            return booking
        except APIError:
            db.session.rollback()
            raise
        except OperationalError as error:
            db.session.rollback()
            if db.engine.dialect.name == 'sqlite' and any(
                marker in str(error.orig).lower() for marker in ('locked', 'busy')
            ):
                raise APIError('BOOKING_CONFLICT', 'Booking capacity is busy; please try again', 409)
            raise
        except IntegrityError:
            db.session.rollback()
            if BookingService._existing_write(key, fingerprint):
                return db.session.get(Booking, booking_id)
            raise
        except Exception:
            db.session.rollback()
            raise

    @staticmethod
    def cancel(booking_id, data=None):
        data = data or {}
        if set(data) - {'idempotencyKey'}:
            raise ValidationError('Booking cancellation contains unsupported fields')
        key, fingerprint = BookingService._write_key(data, booking_id, 'cancel')
        booking = db.session.get(Booking, booking_id)
        late = False
        if booking is not None and booking.status in ('Booked', 'CONFIRMED'):
            window = FREE_CANCEL_WINDOW
            if booking.package_id is not None:
                from app.models.package import MembershipPackage
                pkg = db.session.get(MembershipPackage, booking.package_id)
                if pkg is not None and pkg.package_type == 'weekly':
                    window = timedelta(hours=pkg.cancel_deadline_hours if pkg.cancel_deadline_hours is not None else 2)
            start = datetime.combine(booking.booking_date, booking.start_time, tzinfo=booking_now().tzinfo)
            late = start - booking_now() < window
        result = BookingService._transition(
            booking_id, ('PENDING_PAYMENT', 'CONFIRMED', 'Booked'),
            'Cancelled' if booking is not None and booking.status == 'Booked' else 'CANCELLED',
            'INVALID_CANCEL_STATUS', 'Only pending or confirmed bookings can be cancelled',
            write_key=key, write_fingerprint=fingerprint, release_hold=True,
            extra_values={'cancelled_at': datetime.utcnow(), 'late_cancel': late},
            response_extra={'lateCancel': late},
        )
        if result.status in ('Cancelled', 'CANCELLED'):
            PaymentService.on_booking_cancelled(booking_id)
        package_service.on_booking_cancelled(booking_id)
        if late:
            BookingService._restrict_repeat_late_cancellers(result.phone_number)
        return result

    @staticmethod
    def _restrict_repeat_late_cancellers(phone_number):
        """Block booking after LATE_CANCEL_LIMIT late cancellations inside the lookback window."""
        from app.services.customer_restriction_service import CustomerRestrictionService
        try:
            recent = Booking.query.filter(
                Booking.phone_number.in_(CustomerService.phone_matches(phone_number)),
                Booking.status.in_(('Cancelled', 'CANCELLED')),
                Booking.late_cancel.is_(True),
                Booking.cancelled_at >= datetime.utcnow() - LATE_CANCEL_LOOKBACK,
            ).count()
            if recent >= LATE_CANCEL_LIMIT:
                CustomerRestrictionService.create({
                    'phoneNumber': phone_number,
                    'reason': f'{recent} late cancellations within {LATE_CANCEL_LOOKBACK.days} days',
                }, blocked_by='system')
        except APIError:
            # Already blocked, or the customer record is missing: nothing more to do.
            db.session.rollback()

    @staticmethod
    def checkin(booking_id, therapist_id=None):
        return BookingService._transition(
            booking_id, ('CONFIRMED', 'Booked'), 'CHECKED_IN',
            'INVALID_CHECKIN_STATUS', 'Only confirmed bookings can be checked in', therapist_id,
        )

    @staticmethod
    def start_service(booking_id, therapist_id=None):
        return BookingService._transition(
            booking_id, ('CHECKED_IN', 'CheckedIn'), 'IN_SERVICE',
            'INVALID_START_SERVICE_STATUS', 'Only checked-in bookings can start service', therapist_id,
        )

    @staticmethod
    def checkout(booking_id, therapist_id=None):
        return BookingService._transition(
            booking_id, ('CHECKED_IN', 'IN_SERVICE', 'CheckedIn'), 'COMPLETED',
            'INVALID_CHECKOUT_STATUS', 'Only checked-in bookings can be checked out', therapist_id,
        )

    @staticmethod
    def mark_no_show(booking_id, therapist_id=None):
        return BookingService._transition(
            booking_id, ('CONFIRMED', 'Booked'), 'NO_SHOW',
            'INVALID_NOSHOW_STATUS', 'Only confirmed bookings can be marked no-show', therapist_id,
        )

    @staticmethod
    def _transition(booking_id, expected, target, error_code, message, therapist_id=None,
                    write_key=None, write_fingerprint=None, release_hold=False, extra_values=None, response_extra=None):
        existing = BookingService._existing_write(write_key, write_fingerprint)
        if existing:
            return db.session.get(Booking, booking_id)
        expected_statuses = (expected,) if isinstance(expected, str) else tuple(expected)
        query = Booking.query.filter(Booking.id == booking_id, Booking.status.in_(expected_statuses))
        if therapist_id is not None:
            query = query.filter(or_(
                Booking.therapist_id == therapist_id,
                Booking.booking_therapists.any(BookingTherapist.therapist_id == therapist_id),
            ))
        changed = query.update(
            {'status': target, **(extra_values or {})}, synchronize_session=False
        )
        if not changed:
            db.session.rollback()
            existing = BookingService._existing_write(write_key, write_fingerprint)
            if existing:
                return db.session.get(Booking, booking_id)
            current = db.session.get(Booking, booking_id)
            if current is None:
                raise ResourceNotFound('Booking')
            if therapist_id is not None and not (
                current.therapist_id == therapist_id or any(
                    row.therapist_id == therapist_id for row in current.booking_therapists
                )
            ):
                raise Forbidden('This booking is not assigned to you')
            raise BusinessRuleViolation(error_code, message)
        if target == 'COMPLETED':
            from app.services import loyalty_service
            db.session.expire_all()
            loyalty_service.earn_completed_booking(db.session.get(Booking, booking_id))
        if release_hold:
            booking = db.session.get(Booking, booking_id)
            if booking:
                HoldService.release_for_booking(booking)
        if write_key:
            db.session.add(BookingWriteOperation(
                operation_id=write_key, booking_id=booking_id, action='cancel',
                fingerprint=write_fingerprint,
                response_json=json.dumps({'bookingId': booking_id, 'status': target, **(response_extra or {})}),
            ))
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            if BookingService._existing_write(write_key, write_fingerprint):
                return db.session.get(Booking, booking_id)
            raise
        return db.session.get(Booking, booking_id)

    @staticmethod
    def _booking_to_dict(booking, detailed=False):
        latest_payment = (
            max(booking.payment_attempts, key=lambda p: p.attempt_number)
            if booking.payment_attempts else None
        )
        latest_hold = (
            max(booking.holds, key=lambda h: h.id)
            if booking.holds else None
        )
        original_amount = (
            booking.original_amount
            if booking.original_amount is not None
            else booking.total_amount
        )
        discount_amount = booking.discount_amount or 0
        discount_percent = booking.discount_percent or 0
        created_at = booking.created_at
        if created_at is not None and created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        result = {
            'bookingId': booking.id,
            'bookingCode': booking.booking_code,
            'booking_created_at': created_at.isoformat() if created_at else None,
            'shopId': booking.shop_id,
            'shopName': booking.shop.name if booking.shop else None,
            'phoneNumber': booking.phone_number,
            'customerName': PaymentService._customer_name(booking),
            'bookingDate': booking.booking_date.strftime('%Y-%m-%d'),
            'startTime': booking.start_time.strftime('%H:%M'),
            'endTime': booking.end_time.strftime('%H:%M'),
            'numberOfPeople': booking.number_of_people,
            'status': booking.status,
            'originalAmount': original_amount,
            'loyaltyRank': booking.loyalty_rank,
            'discountPercent': discount_percent,
            'discountAmount': discount_amount,
            'finalAmount': booking.total_amount,
            'totalAmount': booking.total_amount,
            'currency': booking.currency,
            'paymentMethod': PaymentService.canonical_payment_method(booking),
            'paymentStatus': PaymentService.payment_status(booking),
        }
        if booking.status in ('Cancelled', 'CANCELLED'):
            result['lateCancel'] = bool(booking.late_cancel)
        result['totalAmount'] = booking.total_amount
        result['packageId'] = booking.package_id
        result['packageKind'] = booking.package_kind

        if booking.therapist:
            result['therapistId'] = booking.therapist.id
            result['therapistName'] = booking.therapist.name

        therapist_assignments = []
        for bt in booking.booking_therapists:
            therapist_assignments.append({
                'personIndex': bt.person_index,
                'therapistId': bt.therapist.id,
                'therapistName': bt.therapist.name,
                'bedId': bt.bed_id,
                'bedName': bt.bed.name if bt.bed else None,
            })
        if therapist_assignments:
            result['therapistAssignments'] = therapist_assignments

        result['services'] = [{
            'personIndex': s.person_index,
            'courseId': s.course_id,
            'courseName': s.course.name if s.course else None
        } for s in booking.services]

        result['addOns'] = [{
            'personIndex': a.person_index,
            'courseId': a.course_id,
            'courseName': a.course.name if a.course else None
        } for a in booking.addons]

        if detailed:
            if latest_hold:
                result['hold'] = latest_hold.to_dict()
            if latest_payment:
                result['payment'] = latest_payment.to_dict()

            if booking.preferences_json:
                try:
                    result['preferences'] = json.loads(booking.preferences_json)
                except (json.JSONDecodeError, TypeError):
                    result['preferences'] = None

        return result
