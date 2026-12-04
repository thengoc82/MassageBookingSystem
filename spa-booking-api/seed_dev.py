import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from datetime import date, time

from app import create_app
from app.extensions import db
from app.models import Bed, Course, Shop, Therapist, TherapistShift, User

DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']

SHOPS = [
    {
        'name': 'Shinjuku Store', 'address': '1-2-3 Shinjuku, Tokyo', 'phone_number': '03-1234-5678',
        'open_time': time(9, 0), 'close_time': time(21, 0),
        'image_url': '/images/branch-shinjuku.jpg',
        'description': 'Không gian ấm áp ánh nến, 4 phòng giường massage riêng tư. Phù hợp massage toàn thân và head spa thư giãn sau giờ làm.',
        'beds': ['Giường 1', 'Giường 2', 'Giường 3', 'Giường 4'],
    },
    {
        'name': 'Shibuya Store', 'address': '4-5-6 Shibuya, Tokyo', 'phone_number': '03-8765-4321',
        'open_time': time(10, 0), 'close_time': time(22, 0),
        'image_url': '/images/branch-shibuya.jpg',
        'description': 'Chi nhánh mở đến 22:00, 3 giường, chuyên liệu trình aroma và chăm sóc da mặt. Có thể đặt cho nhóm nhỏ.',
        'beds': ['Giường 1', 'Giường 2', 'Giường 3'],
    },
]

COURSE_DEFS = [
    {'name': 'Full Body Massage', 'type': 'main', 'durations': [{'duration': 15, 'price': 1500}, {'duration': 30, 'price': 3000}, {'duration': 45, 'price': 4500}, {'duration': 60, 'price': 6000}]},
    {'name': 'Dry Head Spa', 'type': 'main', 'durations': [{'duration': 15, 'price': 1500}, {'duration': 30, 'price': 3000}]},
    {'name': 'Aromatherapy', 'type': 'main', 'durations': [{'duration': 15, 'price': 3500}, {'duration': 30, 'price': 7000}]},
    {'name': 'Premium Mattress', 'type': 'addon', 'durations': [{'duration': 0, 'price': 1500}]},
    {'name': 'Foot Reflexology', 'type': 'addon', 'durations': [{'duration': 0, 'price': 2000}]},
]

COURSE_DESCRIPTIONS = {
    'Full Body Massage': 'Massage các vùng trên cơ thể, gồm lưng, vai, tay và chân, với lực tay có thể trao đổi theo sở thích. Phù hợp khi bạn muốn thư giãn toàn thân thay vì tập trung vào một vùng riêng.',
    'Dry Head Spa': 'Chăm sóc và massage vùng đầu, da đầu bằng các thao tác khô, không gội tóc. Phù hợp khi bạn thích thư giãn vùng đầu thay vì massage toàn thân.',
    'Aromatherapy': 'Massage kết hợp tinh dầu thơm và các thao tác xoa bóp nhẹ nhàng. Phù hợp khi bạn thích hương tinh dầu và trải nghiệm thư giãn êm dịu, khác với massage đầu khô.',
    'Premium Mattress': 'Dịch vụ bổ sung dùng đệm cao cấp trong buổi massage. Phù hợp khi bạn muốn thay đổi bề mặt nằm cho thoải mái hơn; đây không phải liệu trình massage riêng.',
    'Foot Reflexology': 'Dịch vụ bổ sung tập trung vào bàn chân với các thao tác ấn và xoa bóp. Phù hợp khi bạn thích thư giãn vùng chân bên cạnh dịch vụ chính, khác với massage toàn thân.',
}

# name -> profile. shop_index picks the SHOPS entry the therapist belongs to.
THERAPISTS = [
    {'name': 'Tanaka Yuki', 'gender': 'Female', 'shop_index': 0, 'username': 'tanaka', 'code': 'NV001', 'phone': '0901000001',
     'photo': '/images/staff/yuki.jpg', 'years': 6, 'specialties': 'Massage toàn thân, Aromatherapy',
     'languages': 'Tiếng Việt, English, 日本語', 'bio': 'Sáu năm kinh nghiệm, thế mạnh là liệu trình tinh dầu giúp ngủ sâu.'},
    {'name': 'Suzuki Kenji', 'gender': 'Male', 'shop_index': 0, 'username': 'suzuki', 'code': 'NV002', 'phone': '0901000002',
     'photo': '/images/staff/staff-m1.jpg', 'years': 8, 'specialties': 'Shiatsu, Đá nóng, Massage thể thao',
     'languages': 'Tiếng Việt, 日本語', 'bio': 'Lực tay chắc, phù hợp người đau mỏi vai gáy và lưng.'},
    {'name': 'Sato Mei', 'gender': 'Female', 'shop_index': 0, 'username': 'sato', 'code': 'NV003', 'phone': '0901000003',
     'photo': '/images/staff/mei.jpg', 'years': 3, 'specialties': 'Head spa, Chăm sóc da mặt',
     'languages': 'Tiếng Việt, English', 'bio': 'Nhẹ nhàng, tỉ mỉ, chuyên head spa và massage mặt.'},
    {'name': 'Yamada Taro', 'gender': 'Male', 'shop_index': 0, 'username': 'yamada', 'code': 'NV004', 'phone': '0901000004',
     'photo': '/images/staff/staff-m2.jpg', 'years': 5, 'specialties': 'Massage toàn thân, Thái',
     'languages': 'Tiếng Việt, English', 'bio': 'Kết hợp kỹ thuật Thái và Nhật, nhịp massage đều và sâu.'},
    {'name': 'Watanabe Aoi', 'gender': 'Female', 'shop_index': 0, 'username': 'watanabe', 'code': 'NV005', 'phone': '0901000005',
     'photo': '/images/staff/aoi.jpg', 'years': 4, 'specialties': 'Massage chân, Foot Reflexology',
     'languages': 'Tiếng Việt, English, 日本語', 'bio': 'Giỏi bấm huyệt bàn chân, giúp giảm nặng chân sau cả ngày đứng.'},
    {'name': 'Ito Hana', 'gender': 'Female', 'shop_index': 1, 'username': 'ito', 'code': 'NV006', 'phone': '0901000006',
     'photo': '/images/staff/hana.jpg', 'years': 7, 'specialties': 'Aromatherapy, Chăm sóc da mặt',
     'languages': 'Tiếng Việt, English', 'bio': 'Chuyên liệu trình da mặt và tinh dầu thư giãn.'},
    {'name': 'Kobayashi Ren', 'gender': 'Male', 'shop_index': 1, 'username': 'kobayashi', 'code': 'NV007', 'phone': '0901000007',
     'photo': '/images/staff/staff-m3.jpg', 'years': 5, 'specialties': 'Massage toàn thân, Shiatsu',
     'languages': 'Tiếng Việt, English', 'bio': 'Massage toàn thân cường độ vừa đến mạnh.'},
    {'name': 'Nakamura Sora', 'gender': 'Female', 'shop_index': 1, 'username': 'nakamura', 'code': 'NV008', 'phone': '0901000008',
     'photo': '/images/staff/staff-f1.jpg', 'years': 2, 'specialties': 'Head spa, Massage toàn thân',
     'languages': 'Tiếng Việt', 'bio': 'Trẻ trung, nhiệt tình, hợp khách lần đầu.'},
]


def ensure_shop(spec):
    shop = Shop.query.filter_by(name=spec['name']).first()
    if not shop:
        shop = Shop(name=spec['name'], address=spec['address'], phone_number=spec['phone_number'],
                    status='Open', open_time=spec['open_time'], close_time=spec['close_time'])
        db.session.add(shop)
        db.session.flush()
    shop.image_url = shop.image_url or spec['image_url']
    shop.description = shop.description or spec['description']

    existing_beds = {b.name for b in Bed.query.filter_by(shop_id=shop.id)}
    for bed_name in spec['beds']:
        if bed_name not in existing_beds:
            db.session.add(Bed(shop_id=shop.id, name=bed_name))

    existing_courses = {course.name: course for course in Course.query.filter_by(shop_id=shop.id).all()}
    if not existing_courses:
        for cd in COURSE_DEFS:
            course = Course(shop_id=shop.id, name=cd['name'], course_type=cd['type'],
                            description=COURSE_DESCRIPTIONS[cd['name']])
            course.set_durations(cd['durations'])
            db.session.add(course)
    else:
        for name, course in existing_courses.items():
            if name in COURSE_DESCRIPTIONS and not course.description:
                course.description = COURSE_DESCRIPTIONS[name]
    return shop


def ensure_therapist(spec, shop):
    therapist = Therapist.query.filter_by(name=spec['name']).first()
    created = therapist is None
    if created:
        therapist = Therapist(shop_id=shop.id, name=spec['name'], gender=spec['gender'], status='active')
        db.session.add(therapist)
        db.session.flush()
        therapist.username = spec['username']
        therapist.set_password(f"{spec['username']}123")

    therapist.employee_code = therapist.employee_code or spec['code']
    therapist.phone_number = therapist.phone_number or spec['phone']
    therapist.photo_url = therapist.photo_url or spec['photo']
    if therapist.experience_years is None:
        therapist.experience_years = spec['years']
    therapist.specialties = therapist.specialties or spec['specialties']
    therapist.languages = therapist.languages or spec['languages']
    if not therapist.qualified_courses:
        therapist.qualified_courses = Course.query.filter_by(shop_id=shop.id, status='active').all()
    therapist.bio = therapist.bio or spec['bio']

    if therapist.shifts.count() == 0:
        for day in DAYS:
            db.session.add(TherapistShift(
                therapist_id=therapist.id, day_of_week=day,
                start_time=shop.open_time, end_time=shop.close_time,
                effective_from=date(2026, 1, 1)
            ))
    return therapist, created


def main():
    app = create_app()
    with app.app_context():
        shops = [ensure_shop(spec) for spec in SHOPS]
        db.session.flush()

        created_therapists = []
        for spec in THERAPISTS:
            therapist, created = ensure_therapist(spec, shops[spec['shop_index']])
            if created:
                created_therapists.append(therapist)

        if not User.query.filter_by(username='admin').first():
            admin = User(username='admin', role='admin')
            admin.set_password('admin123')
            db.session.add(admin)
            print('Admin: admin / admin123')

        db.session.commit()
        from app.services import package_service
        package_service.ensure_weekly_seed_plans()
        print(f'Seed ensured: {len(shops)} shops, {Bed.query.count()} beds, {Therapist.query.count()} therapists')
        for therapist in created_therapists:
            print(f'Therapist {therapist.name}: {therapist.username} / {therapist.username}123')


if __name__ == '__main__':
    main()
