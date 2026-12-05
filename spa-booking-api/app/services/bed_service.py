from app.extensions import db
from app.models.bed import Bed
from app.models.booking import Booking, BookingTherapist
from app.services.hold_service import active_occupancy_filter


class BedService:
    """Beds limit how many guests a shop can serve at once, next to therapist availability.

    A shop with no active beds configured does not enforce the limit (not set up yet).
    """

    @staticmethod
    def active_beds(shop_id):
        return Bed.query.filter_by(shop_id=shop_id, status='active').order_by(Bed.id).all()

    @staticmethod
    def occupied_bed_ids(shop_id, date, start_time, end_time, exclude_booking_id=None):
        query = db.session.query(BookingTherapist.bed_id).join(
            Booking, Booking.id == BookingTherapist.booking_id
        ).filter(
            Booking.shop_id == shop_id,
            Booking.booking_date == date,
            active_occupancy_filter(),
            Booking.start_time < end_time,
            Booking.end_time > start_time,
            BookingTherapist.bed_id.isnot(None),
        )
        if exclude_booking_id is not None:
            query = query.filter(Booking.id != exclude_booking_id)
        return {bed_id for (bed_id,) in query.all()}

    @staticmethod
    def free_beds(shop_id, date, start_time, end_time, exclude_booking_id=None, beds=None):
        beds = BedService.active_beds(shop_id) if beds is None else beds
        occupied = BedService.occupied_bed_ids(shop_id, date, start_time, end_time, exclude_booking_id)
        return [bed for bed in beds if bed.id not in occupied]
