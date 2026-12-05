import json
import secrets
from datetime import datetime
from urllib.parse import quote as url_quote

from flask import current_app
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.appointment_hold import AppointmentHold, utc_now
from app.models.booking import Booking
from app.models.course import Course
from app.models.payment_attempt import PaymentAttempt
from app.models.shop import Shop
from app.services.bed_service import BedService
from app.services.hold_service import CONFIRMED_BOOKING_STATUSES, HoldService
from app.services.therapist_service import TherapistService
from app.utils.errors import APIError, BusinessRuleViolation, ResourceNotFound, ValidationError


class PaymentService:
    @staticmethod
    def _generate_transaction_ref(booking_code, attempt_number):
        token = secrets.token_hex(4).upper()
        if current_app.config.get('PAYMENT_PROVIDER', 'sepay') == 'sepay':
            return f'SP{booking_code}{attempt_number:02d}{token}'
        return f'SIM-{booking_code}-{attempt_number:02d}-{token}'

    @staticmethod
    def _sepay_bank_details(transfer_content, amount):
        cfg = current_app.config
        account = str(cfg.get('SEPAY_ACCOUNT_NUMBER') or cfg.get('PAYMENT_BANK_ACCOUNT', ''))
        sepay_bank = str(cfg.get('SEPAY_BANK_CODE') or '')
        is_test_va = sepay_bank == '0000000001' or account.upper().startswith('SBSEPAY')
        if sepay_bank:
            # qr.sepay.vn/img rejects sandbox bank code '0000000001'; use PAYMENT_BANK_BIN (e.g. 970436)
            # so SePay still generates a valid image/png QR for the Test VA account.
            qr_bank = str(cfg.get('PAYMENT_BANK_BIN', '970436')) if sepay_bank == '0000000001' else sepay_bank
            qr_image_url = (
                f"https://qr.sepay.vn/img?acc={url_quote(account)}"
                f"&bank={url_quote(qr_bank)}"
                f"&amount={amount}&des={url_quote(transfer_content)}"
            )
            bank_name = cfg.get('PAYMENT_BANK_NAME', 'SePay')
        else:
            qr_image_url = (
                f"https://img.vietqr.io/image/{cfg.get('PAYMENT_BANK_BIN', '970436')}-{url_quote(account)}-compact2.png"
                f"?amount={amount}&addInfo={url_quote(transfer_content)}"
                f"&accountName={url_quote(cfg.get('PAYMENT_BANK_HOLDER', ''))}"
            )
            bank_name = cfg.get('PAYMENT_BANK_NAME', 'Vietcombank')
        return {
            'bankName': bank_name,
            'bankCode': sepay_bank or str(cfg.get('PAYMENT_BANK_BIN', '')),
            'accountNumber': account,
            'accountHolder': cfg.get('PAYMENT_BANK_HOLDER', ''),
            'transferContent': transfer_content,
            'amount': amount,
            'qrImageUrl': qr_image_url,
            'isTestVa': is_test_va,
        }

    @staticmethod
    def _build_qr_payload(booking, transaction_ref, amount, currency, expires_at):
        return json.dumps({
            'type': 'SIMULATED_QR_PAYMENT',
            'disclaimer': 'SIMULATED PAYMENT - NOT A REAL TRANSACTION',
            'bookingCode': booking.booking_code,
            'transactionRef': transaction_ref,
            'amount': amount,
            'currency': currency,
            'expiresAt': expires_at.isoformat() + 'Z',
        }, separators=(',', ':'), ensure_ascii=False)

    @staticmethod
    def create_initial_attempt(booking, hold, amount, currency='VND', now=None):
        current = now or utc_now()
        tx_ref = PaymentService._generate_transaction_ref(booking.booking_code, 1)
        qr_payload = PaymentService._build_qr_payload(booking, tx_ref, amount, currency, hold.expires_at)
        payment = PaymentAttempt(
            booking_id=booking.id,
            hold_id=hold.id,
            transaction_ref=tx_ref,
            amount=amount,
            currency=currency,
            status='PENDING',
            attempt_number=1,
            qr_payload=qr_payload,
            created_at=current,
            expires_at=hold.expires_at,
        )
        db.session.add(payment)
        db.session.flush()
        return payment

    @staticmethod
    def _lock_shop_and_booking(booking_id):
        if db.engine.dialect.name == 'sqlite':
            db.session.connection().exec_driver_sql('BEGIN IMMEDIATE')
            booking = db.session.get(Booking, booking_id)
            shop = db.session.get(Shop, booking.shop_id) if booking else None
            return shop, booking
        shop_id = db.session.query(Booking.shop_id).filter_by(id=booking_id).scalar()
        if not shop_id:
            return None, None
        shop = Shop.query.filter_by(id=shop_id).with_for_update().first()
        booking = Booking.query.filter_by(id=booking_id).with_for_update().populate_existing().first()
        return shop, booking

    @staticmethod
    def _itemized_courses(booking):
        try:
            prefs = json.loads(booking.preferences_json) if booking.preferences_json else {}
        except (TypeError, json.JSONDecodeError):
            prefs = {}
        selected_courses = prefs.get('selectedCourses') if isinstance(prefs, dict) else None
        selected_map = {}
        if isinstance(selected_courses, list):
            for entry in selected_courses:
                if isinstance(entry, dict) and entry.get('courseId'):
                    selected_map[entry['courseId']] = entry

        items = []
        seen_ids = set()
        for kind, rows in (('main', booking.services), ('addon', booking.addons)):
            for row in rows:
                if row.course_id in seen_ids:
                    continue
                seen_ids.add(row.course_id)
                course = row.course or db.session.get(Course, row.course_id)
                chosen = selected_map.get(row.course_id)
                if chosen:
                    duration = chosen['duration']
                    price = chosen['price']
                elif course:
                    opts = course.get_bookable_durations()
                    duration = opts[0]['duration'] if opts else (course.duration or 0)
                    price = opts[0]['price'] if opts else (course.price or 0)
                else:
                    duration, price = 0, 0
                items.append({
                    'courseId': row.course_id,
                    'courseName': course.name if course else f'Course #{row.course_id}',
                    'courseType': kind,
                    'duration': duration,
                    'unitPrice': price,
                    'guests': booking.number_of_people,
                    'subtotal': price * booking.number_of_people,
                })
        return items

    @staticmethod
    def _invoice_payload(booking, hold=None, payment=None, history=None):
        from app.services.booking_service import BookingService
        booking_dict = BookingService._booking_to_dict(booking, detailed=True)
        booking_dict['totalAmount'] = booking.total_amount
        booking_dict['currency'] = booking.currency
        items = PaymentService._itemized_courses(booking)
        if booking_dict.get('totalAmount') is None:
            booking_dict['totalAmount'] = sum(item['subtotal'] for item in items)
        booking_dict['itemizedCourses'] = items
        if hold is None:
            hold = AppointmentHold.query.filter_by(booking_id=booking.id).order_by(AppointmentHold.id.desc()).first()
        if history is None:
            history = PaymentAttempt.query.filter_by(booking_id=booking.id).order_by(PaymentAttempt.attempt_number.asc()).all()
        if payment is None and history:
            payment = next((p for p in reversed(history) if p.status == 'PENDING'), history[-1])
        provider = current_app.config.get('PAYMENT_PROVIDER', 'sepay')
        environment = current_app.config.get('PAYMENT_ENVIRONMENT', 'test')
        is_simulated = provider == 'simulated'
        bank = (
            PaymentService._sepay_bank_details(payment.transaction_ref, payment.amount)
            if payment and payment.status == 'PENDING' and not is_simulated
            else None
        )
        return {
            'booking': booking_dict,
            'hold': hold.to_dict() if hold else None,
            'payment': payment.to_dict() if payment else None,
            'paymentHistory': [p.to_dict() for p in history],
            'paymentProvider': provider,
            'paymentEnvironment': environment,
            'bank': bank,
            'simulated': is_simulated,
            'disclaimer': (
                'SIMULATED PAYMENT - NOT A REAL TRANSACTION'
                if is_simulated
                else ('SEPAY TEST MODE - SANDBOX TRANSACTION' if environment == 'test' else None)
            ),
        }

    @staticmethod
    def get_invoice_and_payment(booking_id):
        now = utc_now()
        booking = db.session.get(Booking, booking_id)
        if not booking:
            raise ResourceNotFound('Booking')
        active_hold = AppointmentHold.query.filter_by(
            booking_id=booking_id, status='ACTIVE'
        ).order_by(AppointmentHold.id.desc()).first()
        if active_hold and active_hold.expires_at <= now:
            _, booking = PaymentService._lock_shop_and_booking(booking_id)
            HoldService.expire_stale_holds(shop_id=booking.shop_id, booking_date=booking.booking_date, now=now)
            db.session.commit()
        return PaymentService._invoice_payload(booking)

    @staticmethod
    def create_retry_attempt(booking_id, idempotency_key=None):
        now = utc_now()
        try:
            shop, booking = PaymentService._lock_shop_and_booking(booking_id)
            if not booking:
                raise ResourceNotFound('Booking')
            HoldService.expire_stale_holds(shop_id=shop.id, booking_date=booking.booking_date, now=now)

            if booking.status in CONFIRMED_BOOKING_STATUSES:
                raise APIError('ALREADY_PAID', 'Booking is already confirmed and paid', 409)
            if booking.status == 'EXPIRED':
                db.session.commit()
                raise BusinessRuleViolation('HOLD_EXPIRED', 'Appointment hold has expired; please choose another time')
            if booking.status != 'PENDING_PAYMENT':
                raise BusinessRuleViolation('INVALID_PAYMENT_STATE', f'Cannot pay for booking in status {booking.status}')

            hold = AppointmentHold.query.filter_by(
                booking_id=booking.id, status='ACTIVE'
            ).order_by(AppointmentHold.id.desc()).first()
            if not hold or hold.expires_at <= now:
                if hold:
                    HoldService._mark_hold_expired(hold, now)
                else:
                    booking.status = 'EXPIRED'
                db.session.commit()
                raise BusinessRuleViolation('HOLD_EXPIRED', 'Appointment hold has expired; please choose another time')

            if idempotency_key:
                existing = PaymentAttempt.query.filter_by(idempotency_key=idempotency_key).first()
                if existing:
                    if existing.booking_id != booking.id:
                        raise APIError('IDEMPOTENCY_CONFLICT', 'Payment idempotency key belongs to another booking', 409)
                    db.session.commit()
                    return PaymentService._invoice_payload(booking, hold=hold, payment=existing)

            pending = PaymentAttempt.query.filter_by(
                booking_id=booking.id, status='PENDING'
            ).order_by(PaymentAttempt.attempt_number.desc()).first()
            if pending:
                db.session.commit()
                return PaymentService._invoice_payload(booking, hold=hold, payment=pending)

            last_attempt = PaymentAttempt.query.filter_by(
                booking_id=booking.id
            ).order_by(PaymentAttempt.attempt_number.desc()).first()
            next_num = (last_attempt.attempt_number + 1) if last_attempt else 1
            amount = booking.total_amount if booking.total_amount is not None else sum(
                item['subtotal'] for item in PaymentService._itemized_courses(booking)
            )
            tx_ref = PaymentService._generate_transaction_ref(booking.booking_code, next_num)
            qr_payload = PaymentService._build_qr_payload(booking, tx_ref, amount, booking.currency, hold.expires_at)
            attempt = PaymentAttempt(
                booking_id=booking.id,
                hold_id=hold.id,
                transaction_ref=tx_ref,
                idempotency_key=idempotency_key,
                amount=amount,
                currency=booking.currency,
                status='PENDING',
                attempt_number=next_num,
                qr_payload=qr_payload,
                created_at=now,
                expires_at=hold.expires_at,
            )
            db.session.add(attempt)
            db.session.commit()
            return PaymentService._invoice_payload(booking, hold=hold, payment=attempt)
        except APIError:
            db.session.rollback()
            raise

    @staticmethod
    def confirm_attempt_from_sepay(attempt_id, actor='sepay_hmac', now=None):
        """Confirm a pending PaymentAttempt and its AppointmentHold from a verified SePay webhook."""
        current = now or utc_now()
        try:
            attempt = db.session.get(PaymentAttempt, attempt_id)
            if not attempt:
                raise ResourceNotFound('PaymentAttempt')
            shop, booking = PaymentService._lock_shop_and_booking(attempt.booking_id)
            if not booking:
                raise ResourceNotFound('Booking')
            attempt = db.session.get(PaymentAttempt, attempt_id)
            if attempt.status == 'PAID':
                db.session.commit()
                return attempt
            HoldService.expire_stale_holds(shop_id=shop.id, booking_date=booking.booking_date, now=current)
            hold = db.session.get(AppointmentHold, attempt.hold_id) if attempt.hold_id else None
            if (
                booking.status != 'PENDING_PAYMENT'
                or attempt.status != 'PENDING'
                or attempt.expires_at <= current
                or not hold
                or hold.status != 'ACTIVE'
                or hold.expires_at <= current
            ):
                if hold and hold.status == 'ACTIVE' and hold.expires_at <= current:
                    HoldService._mark_hold_expired(hold, current)
                db.session.commit()
                raise BusinessRuleViolation('HOLD_EXPIRED', 'Appointment hold or payment attempt has expired')

            PaymentService._revalidate_hold_capacity(booking)

            attempt.status = 'PAID'
            attempt.processed_at = current
            attempt.failure_reason = None
            hold.status = 'CONVERTED'
            hold.converted_at = current
            booking.status = 'CONFIRMED'
            booking.payment_method = 'QR'

            from app.models.payment import Payment
            from app.services import loyalty_service, payment_service as UnifiedPaymentService
            open_payment = next((p for p in booking.payments if p.status in ('pending', 'paid')), None)
            if open_payment is not None and open_payment.status == 'pending':
                open_payment.status = 'cancelled'
                db.session.flush()
                open_payment = None
            if open_payment is None:
                tier = loyalty_service.current_tier(booking.customer_id, current)
                synced_payment = Payment(
                    booking_id=booking.id,
                    customer_id=booking.customer_id,
                    method='qr',
                    status='paid',
                    subtotal=attempt.amount,
                    tier_name=tier['name'],
                    tier_discount=0,
                    points_used=0,
                    points_discount=0,
                    amount=attempt.amount,
                    reference=attempt.transaction_ref,
                    bill_number=UnifiedPaymentService._next_bill_number(current),
                    confirmed_by=actor,
                    paid_at=current,
                )
                db.session.add(synced_payment)

            from app.services.booking_service import BookingService
            BookingService._call_pos_api(booking)

            db.session.commit()
            return attempt
        except APIError:
            db.session.rollback()
            raise
        except IntegrityError:
            db.session.rollback()
            if idempotency_key:
                existing = PaymentAttempt.query.filter_by(idempotency_key=idempotency_key).first()
                if existing and existing.booking_id == booking_id:
                    return PaymentService._invoice_payload(db.session.get(Booking, booking_id), payment=existing)
            raise APIError('PAYMENT_CONFLICT', 'Could not create payment attempt; please retry', 409)

    @staticmethod
    def process_simulated_payment(
        booking_id,
        *,
        outcome='success',
        amount=None,
        transaction_ref=None,
        idempotency_key=None,
        failure_reason=None,
    ):
        if outcome not in ('success', 'failure'):
            raise ValidationError("outcome must be 'success' or 'failure'")
        if amount is not None and (type(amount) is not int or amount < 0):
            raise ValidationError('amount must be a non-negative integer')

        now = utc_now()
        try:
            shop, booking = PaymentService._lock_shop_and_booking(booking_id)
            if not booking:
                raise ResourceNotFound('Booking')

            if idempotency_key:
                existing = PaymentAttempt.query.filter_by(idempotency_key=idempotency_key).first()
                if existing:
                    if existing.booking_id != booking.id:
                        raise APIError('IDEMPOTENCY_CONFLICT', 'Payment idempotency key belongs to another booking', 409)
                    if existing.status in ('PAID', 'FAILED', 'EXPIRED'):
                        db.session.commit()
                        payload = PaymentService._invoice_payload(booking, payment=existing)
                        payload['idempotentReplay'] = True
                        return payload

            HoldService.expire_stale_holds(shop_id=shop.id, booking_date=booking.booking_date, now=now)

            expected_amount = booking.total_amount if booking.total_amount is not None else sum(
                item['subtotal'] for item in PaymentService._itemized_courses(booking)
            )
            if amount is not None and amount != expected_amount:
                raise ValidationError(f'Payment amount {amount} does not match booking total {expected_amount}')

            # Older courseId bookings are immediately Booked. If their owner chooses
            # the simulated checkout, prepare the same hold and attempt used by the
            # newer services booking flow before processing that checkout.
            if (booking.status == 'Booked' and booking.package_id is None
                    and not booking.payments and not booking.payment_attempts):
                hold = HoldService.create_hold(
                    booking,
                    [row.therapist_id for row in booking.booking_therapists],
                    [row.bed_id for row in booking.booking_therapists],
                    now=now,
                )
                PaymentService.create_initial_attempt(booking, hold, expected_amount, now=now)
                booking.status = 'PENDING_PAYMENT'
                db.session.flush()

            if booking.status in CONFIRMED_BOOKING_STATUSES:
                paid_attempt = PaymentAttempt.query.filter_by(
                    booking_id=booking.id, status='PAID'
                ).order_by(PaymentAttempt.id.desc()).first()
                if paid_attempt and transaction_ref and paid_attempt.transaction_ref == transaction_ref:
                    db.session.commit()
                    payload = PaymentService._invoice_payload(booking, payment=paid_attempt)
                    payload['idempotentReplay'] = True
                    return payload
                raise APIError('ALREADY_PAID', 'Booking is already confirmed and paid', 409)

            if booking.status == 'EXPIRED':
                db.session.commit()
                raise BusinessRuleViolation('HOLD_EXPIRED', 'Appointment hold has expired; please choose another time')

            if booking.status != 'PENDING_PAYMENT':
                raise BusinessRuleViolation('INVALID_PAYMENT_STATE', f'Booking cannot be paid in status {booking.status}')

            hold = AppointmentHold.query.filter_by(
                booking_id=booking.id, status='ACTIVE'
            ).order_by(AppointmentHold.id.desc()).first()
            if not hold or hold.expires_at <= now:
                if hold:
                    HoldService._mark_hold_expired(hold, now)
                else:
                    booking.status = 'EXPIRED'
                db.session.commit()
                raise BusinessRuleViolation('HOLD_EXPIRED', 'Appointment hold has expired; please choose another time')

            attempt = None
            if transaction_ref:
                attempt = PaymentAttempt.query.filter_by(
                    booking_id=booking.id, transaction_ref=transaction_ref
                ).first()
                if not attempt:
                    raise ResourceNotFound('PaymentAttempt')
                if attempt.status == 'PAID':
                    db.session.commit()
                    payload = PaymentService._invoice_payload(booking, hold=hold, payment=attempt)
                    payload['idempotentReplay'] = True
                    return payload
                if attempt.status != 'PENDING':
                    raise BusinessRuleViolation('INVALID_PAYMENT_ATTEMPT', f'Payment attempt is already {attempt.status}')
            else:
                attempt = PaymentAttempt.query.filter_by(
                    booking_id=booking.id, status='PENDING'
                ).order_by(PaymentAttempt.attempt_number.desc()).first()

            if attempt is None:
                last = PaymentAttempt.query.filter_by(
                    booking_id=booking.id
                ).order_by(PaymentAttempt.attempt_number.desc()).first()
                next_num = (last.attempt_number + 1) if last else 1
                tx_ref = PaymentService._generate_transaction_ref(booking.booking_code, next_num)
                attempt = PaymentAttempt(
                    booking_id=booking.id,
                    hold_id=hold.id,
                    transaction_ref=tx_ref,
                    amount=expected_amount,
                    currency=booking.currency,
                    status='PENDING',
                    attempt_number=next_num,
                    qr_payload=PaymentService._build_qr_payload(booking, tx_ref, expected_amount, booking.currency, hold.expires_at),
                    created_at=now,
                    expires_at=hold.expires_at,
                )
                db.session.add(attempt)

            if idempotency_key and not attempt.idempotency_key:
                attempt.idempotency_key = idempotency_key

            if outcome == 'failure':
                attempt.status = 'FAILED'
                attempt.processed_at = now
                attempt.failure_reason = (failure_reason or 'Simulated payment failed').strip()[:255]
                db.session.commit()
                return PaymentService._invoice_payload(booking, hold=hold, payment=attempt)

            # Revalidate therapist and bed availability before converting hold -> CONFIRMED.
            PaymentService._revalidate_hold_capacity(booking)

            attempt.status = 'PAID'
            attempt.processed_at = now
            attempt.failure_reason = None
            hold.status = 'CONVERTED'
            hold.converted_at = now
            booking.status = 'CONFIRMED'
            booking.payment_method = 'QR'

            from app.models.payment import Payment
            from app.services import loyalty_service, payment_service as UnifiedPaymentService
            open_payment = next((p for p in booking.payments if p.status in ('pending', 'paid')), None)
            if open_payment is not None and open_payment.status == 'pending':
                open_payment.status = 'cancelled'
                db.session.flush()
                open_payment = None
            if open_payment is None:
                tier = loyalty_service.current_tier(booking.customer_id, now)
                synced_payment = Payment(
                    booking_id=booking.id,
                    customer_id=booking.customer_id,
                    method='qr',
                    status='paid',
                    subtotal=expected_amount,
                    tier_name=tier['name'],
                    tier_discount=0,
                    points_used=0,
                    points_discount=0,
                    amount=expected_amount,
                    reference=booking.booking_code,
                    bill_number=UnifiedPaymentService._next_bill_number(now),
                    confirmed_by='simulated_qr',
                    paid_at=now,
                )
                db.session.add(synced_payment)

            from app.services.booking_service import BookingService
            BookingService._call_pos_api(booking)

            db.session.commit()
            return PaymentService._invoice_payload(booking, hold=hold, payment=attempt)
        except APIError:
            db.session.rollback()
            raise

    @staticmethod
    def confirm_attempt_from_sepay(attempt_id, actor='sepay_hmac', now=None):
        """Confirm a pending PaymentAttempt and its AppointmentHold from a verified SePay webhook."""
        current = now or utc_now()
        try:
            attempt = db.session.get(PaymentAttempt, attempt_id)
            if not attempt:
                raise ResourceNotFound('PaymentAttempt')
            shop, booking = PaymentService._lock_shop_and_booking(attempt.booking_id)
            if not booking:
                raise ResourceNotFound('Booking')
            attempt = db.session.get(PaymentAttempt, attempt_id)
            if attempt.status == 'PAID':
                db.session.commit()
                return attempt
            HoldService.expire_stale_holds(shop_id=shop.id, booking_date=booking.booking_date, now=current)
            hold = db.session.get(AppointmentHold, attempt.hold_id) if attempt.hold_id else None
            if (
                booking.status != 'PENDING_PAYMENT'
                or attempt.status != 'PENDING'
                or attempt.expires_at <= current
                or not hold
                or hold.status != 'ACTIVE'
                or hold.expires_at <= current
            ):
                if hold and hold.status == 'ACTIVE' and hold.expires_at <= current:
                    HoldService._mark_hold_expired(hold, current)
                db.session.commit()
                raise BusinessRuleViolation('HOLD_EXPIRED', 'Appointment hold or payment attempt has expired')

            PaymentService._revalidate_hold_capacity(booking)

            attempt.status = 'PAID'
            attempt.processed_at = current
            attempt.failure_reason = None
            hold.status = 'CONVERTED'
            hold.converted_at = current
            booking.status = 'CONFIRMED'
            booking.payment_method = 'QR'

            from app.models.payment import Payment
            from app.services import loyalty_service, payment_service as UnifiedPaymentService
            open_payment = next((p for p in booking.payments if p.status in ('pending', 'paid')), None)
            if open_payment is not None and open_payment.status == 'pending':
                open_payment.status = 'cancelled'
                db.session.flush()
                open_payment = None
            if open_payment is None:
                tier = loyalty_service.current_tier(booking.customer_id, current)
                synced_payment = Payment(
                    booking_id=booking.id,
                    customer_id=booking.customer_id,
                    method='qr',
                    status='paid',
                    subtotal=attempt.amount,
                    tier_name=tier['name'],
                    tier_discount=0,
                    points_used=0,
                    points_discount=0,
                    amount=attempt.amount,
                    reference=attempt.transaction_ref,
                    bill_number=UnifiedPaymentService._next_bill_number(current),
                    confirmed_by=actor,
                    paid_at=current,
                )
                db.session.add(synced_payment)

            from app.services.booking_service import BookingService
            BookingService._call_pos_api(booking)

            db.session.commit()
            return attempt
        except APIError:
            db.session.rollback()
            raise

    @staticmethod
    def _revalidate_hold_capacity(booking):
        assigned_therapist_ids = [bt.therapist_id for bt in booking.booking_therapists]
        if not assigned_therapist_ids and booking.therapist_id:
            assigned_therapist_ids = [booking.therapist_id]
        free_therapists = TherapistService.find_available_therapists(
            booking.shop_id,
            booking.booking_date,
            booking.start_time,
            booking.end_time,
            exclude_booking_id=booking.id,
        )
        free_therapist_ids = {t.id for t in free_therapists}
        if any(tid not in free_therapist_ids for tid in assigned_therapist_ids):
            raise BusinessRuleViolation('SLOT_UNAVAILABLE', 'Assigned therapist is no longer available')

        active_beds = BedService.active_beds(booking.shop_id)
        if active_beds:
            free_bed_ids = {
                b.id for b in BedService.free_beds(
                    booking.shop_id,
                    booking.booking_date,
                    booking.start_time,
                    booking.end_time,
                    exclude_booking_id=booking.id,
                    beds=active_beds,
                )
            }
            assigned_bed_ids = [bt.bed_id for bt in booking.booking_therapists if bt.bed_id is not None]
            if any(bid not in free_bed_ids for bid in assigned_bed_ids):
                raise BusinessRuleViolation('NO_BED_AVAILABLE', 'Assigned bed is no longer available')

    @staticmethod
    def analytics_summary(shop_id=None):
        query = PaymentAttempt.query.join(Booking, Booking.id == PaymentAttempt.booking_id)
        if shop_id is not None:
            query = query.filter(Booking.shop_id == shop_id)
        attempts = query.all()

        paid_attempts = [p for p in attempts if p.status == 'PAID']
        failed_attempts = [p for p in attempts if p.status == 'FAILED']
        expired_attempts = [p for p in attempts if p.status == 'EXPIRED']

        completed_revenue = sum(
            p.amount for p in paid_attempts
            if p.booking and p.booking.status in ('COMPLETED', 'CheckedOut')
        )
        paid_no_shows = [
            p for p in paid_attempts
            if p.booking and p.booking.status == 'NO_SHOW'
        ]

        return {
            'simulated': True,
            'disclaimer': 'SIMULATED FINANCIAL DATA - NOT REAL MONEY',
            'totalSimulatedPayments': len(attempts),
            'successfulSimulatedPayments': len(paid_attempts),
            'failedPaymentAttempts': len(failed_attempts),
            'expiredPaymentAttempts': len(expired_attempts),
            'totalSimulatedPaidAmount': sum(p.amount for p in paid_attempts),
            'completedServiceRevenue': completed_revenue,
            'paidNoShowCount': len(paid_no_shows),
            'paidNoShowAmount': sum(p.amount for p in paid_no_shows),
        }
