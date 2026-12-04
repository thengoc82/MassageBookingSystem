"""One customer profile for several phone numbers.

A phone number is a ``Customer`` row. Linking points the other phone's row at the profile owner
(``profile_id``), so Reward Points, spend and rank are shared while every booking keeps the phone it
was made with. Control of the second phone is proved with the same one-time code as booking access.
"""
from app.extensions import db
from app.models.customer import Customer
from app.services.booking_access import canonical_phone, phone_aliases
from app.services.customer_service import CustomerService
from app.utils.errors import BusinessRuleViolation, ValidationError

MAX_LINKED_PHONES = 5


def root_id(customer_id):
    row = db.session.query(Customer.id, Customer.profile_id).filter(Customer.id == customer_id).first()
    if row is None:
        return customer_id
    return row.profile_id or row.id


def profile_ids(customer_id):
    """Every customer id sharing this one's profile (itself included)."""
    root = root_id(customer_id)
    linked = [row.id for row in db.session.query(Customer.id).filter(Customer.profile_id == root).all()]
    return [root, *linked]


def profile_customers(phone):
    """All Customer rows in the profile of a phone number ([] if the phone has never booked)."""
    customers = CustomerService.matching_customers(phone)
    if not customers:
        return []
    ids = profile_ids(customers[0].id)
    return Customer.query.filter(Customer.id.in_(ids)).order_by(Customer.id).all()


def profile_phones(phone):
    """The phone itself plus every linked phone, in all spellings the bookings might use."""
    phones = []
    for customer in profile_customers(phone):
        for alias in phone_aliases(customer.phone_number):
            if alias not in phones:
                phones.append(alias)
    for alias in phone_aliases(phone):
        if alias not in phones:
            phones.append(alias)
    return phones


def same_profile(phone, other):
    return other in profile_phones(phone) or canonical_phone(other) in profile_phones(phone)


def describe(phone):
    customers = profile_customers(phone)
    if not customers:
        return {'phones': [{'phoneNumber': canonical_phone(phone), 'isOwner': True}], 'maxPhones': MAX_LINKED_PHONES}
    root = root_id(customers[0].id)
    return {
        'phones': [{'phoneNumber': c.phone_number, 'isOwner': c.id == root} for c in customers],
        'maxPhones': MAX_LINKED_PHONES,
    }


def link(current_phone, other_phone):
    """Add ``other_phone`` (already proven by code) to the profile of ``current_phone``."""
    current, other = canonical_phone(current_phone), canonical_phone(other_phone)
    if current == other:
        raise ValidationError('Enter a different phone number to link')
    try:
        owner = CustomerService.find_or_create(current)
        if not CustomerService.check_eligibility(other, lock=True)['isEligible']:
            raise BusinessRuleViolation('CUSTOMER_BLOCKED', 'This phone number cannot be linked')
        second = CustomerService.find_or_create(other)
        owner_root = root_id(owner.id)
        if root_id(second.id) == owner_root:
            raise BusinessRuleViolation('ALREADY_LINKED', 'This phone number is already in your profile')
        # A phone that already owns, or belongs to, another profile cannot be pulled into this one.
        if second.profile_id is not None or db.session.query(Customer.id).filter(
                Customer.profile_id == second.id).first() is not None:
            raise BusinessRuleViolation('PHONE_IN_OTHER_PROFILE', 'This phone number already belongs to another profile')
        if len(profile_ids(owner.id)) >= MAX_LINKED_PHONES:
            raise BusinessRuleViolation('PROFILE_FULL', f'A profile can hold up to {MAX_LINKED_PHONES} phone numbers')
        second.profile_id = owner_root
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    return describe(current)


def unlink(phone):
    """Detach ``phone`` from its profile. Bookings, points and spend stay with the phone that earned them.

    Unlinking the owner hands the profile to the oldest remaining linked phone.
    """
    from app.services.loyalty_service import refresh_rank
    matches = CustomerService.matching_customers(phone)
    if not matches:
        raise BusinessRuleViolation('NOT_LINKED', 'This phone number is not linked to any profile')
    target = matches[0]
    root = root_id(target.id)
    members = [c for c in Customer.query.filter(Customer.id.in_(profile_ids(target.id))).order_by(Customer.id).all()]
    if len(members) < 2:
        raise BusinessRuleViolation('NOT_LINKED', 'This phone number is not linked to any other phone')
    try:
        if target.id == root:
            rest = [c for c in members if c.id != target.id]
            new_root = rest[0]
            new_root.profile_id = None
            for other in rest[1:]:
                other.profile_id = new_root.id
        target.profile_id = None
        db.session.flush()
        for member in (target, *[c for c in members if c.id != target.id]):
            refresh_rank(member)
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    return describe(phone)
