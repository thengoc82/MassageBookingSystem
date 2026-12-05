"""Tạo dữ liệu minh họa tiếng Việt trong cơ sở dữ liệu demo_vi.db.

Chạy từ thư mục spa-booking-api:
    DATABASE_URL=sqlite:///demo_vi.db ../venv/bin/python -m flask --app run:app db upgrade
    DATABASE_URL=sqlite:///demo_vi.db ../venv/bin/python seed_vi_demo.py

Có thể chạy lại lệnh tạo dữ liệu mà không thêm bản ghi trùng.
"""

import os
from datetime import date, time

from sqlalchemy import inspect

if __name__ == "__main__":
    if os.environ.get("DATABASE_URL") not in (None, "sqlite:///demo_vi.db"):
        raise SystemExit("Tệp này chỉ tạo dữ liệu trong cơ sở dữ liệu demo_vi.db.")
    os.environ["DATABASE_URL"] = "sqlite:///demo_vi.db"

from app import create_app
from app.extensions import db
from app.models import Bed, Course, Shop, Therapist, TherapistShift, User


DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
EFFECTIVE_FROM = date(2026, 1, 1)

COURSES = {
    "toan_than": ("Massage toàn thân", "main", [(30, 300000), (60, 500000), (90, 720000)]),
    "goi_dau": ("Gội đầu dưỡng sinh", "main", [(30, 220000), (60, 400000)]),
    "massage_chan": ("Massage chân", "main", [(30, 240000), (60, 430000)]),
    "tinh_dau": ("Massage tinh dầu", "main", [(60, 550000), (90, 780000)]),
    "da_nong": ("Massage đá nóng", "main", [(60, 590000), (90, 820000)]),
    "da_mat": ("Chăm sóc da mặt", "main", [(45, 390000), (60, 490000)]),
    "co_vai_gay": ("Massage cổ vai gáy", "main", [(30, 260000), (60, 460000)]),
    "ngam_chan": ("Ngâm chân thảo mộc", "addon", [(15, 90000)]),
    "dap_mat_na": ("Đắp mặt nạ thư giãn", "addon", [(15, 110000)]),
}
COURSE_DESCRIPTIONS = {
    "toan_than": "Massage các vùng trên cơ thể, gồm lưng, vai, tay và chân, với lực tay có thể trao đổi theo sở thích. Phù hợp khi bạn muốn thư giãn toàn thân thay vì tập trung vào một vùng riêng.",
    "goi_dau": "Gội và chăm sóc tóc, da đầu kết hợp thao tác massage da đầu nhẹ nhàng. Phù hợp khi bạn thích trải nghiệm thư giãn vùng đầu, khác với massage cơ thể hoặc chăm sóc da mặt.",
    "massage_chan": "Massage tập trung vào bàn chân và cẳng chân với các thao tác xoa bóp. Phù hợp khi bạn muốn thư giãn riêng vùng chân thay vì massage toàn thân.",
    "tinh_dau": "Massage cơ thể kết hợp tinh dầu và các thao tác xoa bóp nhẹ nhàng. Phù hợp khi bạn thích hương tinh dầu và trải nghiệm thư giãn êm dịu, khác với massage đá nóng dùng nhiệt ấm.",
    "da_nong": "Massage cơ thể kết hợp đá ấm và các thao tác xoa bóp. Phù hợp khi bạn thích cảm giác ấm trong lúc thư giãn, khác với massage tinh dầu chú trọng hương thơm.",
    "da_mat": "Chăm sóc da mặt với các thao tác nhẹ nhàng trên vùng mặt. Phù hợp khi bạn muốn dành thời gian thư giãn và chăm sóc riêng vùng mặt, thay vì massage cơ thể hoặc gội đầu.",
    "co_vai_gay": "Massage tập trung vào vùng cổ, vai và gáy bằng các thao tác xoa bóp; bạn có thể trao đổi về lực tay mong muốn. Phù hợp khi bạn muốn thư giãn riêng vùng này thay vì massage toàn thân.",
    "ngam_chan": "Dịch vụ bổ sung ngâm bàn chân trong nước thảo mộc ấm. Phù hợp khi bạn thích thư giãn với nước ấm trước hoặc cùng dịch vụ chính; khác với massage chân vì không tập trung vào xoa bóp.",
    "dap_mat_na": "Dịch vụ bổ sung đắp mặt nạ trong thời gian thư giãn. Phù hợp khi bạn muốn thêm bước chăm sóc vùng mặt vào buổi hẹn, khác với liệu trình chăm sóc da mặt riêng.",
}
COMMON_COURSES = ("toan_than", "goi_dau", "massage_chan", "tinh_dau", "ngam_chan", "dap_mat_na")

SHOPS = (
    {
        "name": "An Nhiên - Bến Thành",
        "address": "123 đường Nguyễn Huệ, Thành phố Hồ Chí Minh",
        "phone": "0280000101", "open": time(9), "close": time(21),
        "image": "/images/branch-shinjuku.jpg", "beds": 4, "special_course": "da_nong",
        "staff": (
            ("Nguyễn Thị Lan", "Female", 6), ("Trần Minh Quân", "Male", 8),
            ("Lê Thu Hà", "Female", 4), ("Phạm Quốc Bảo", "Male", 5),
            ("Võ Ngọc Mai", "Female", 7),
        ),
    },
    {
        "name": "An Nhiên - Thảo Điền",
        "address": "45 đường Xuân Thủy, Thành phố Hồ Chí Minh",
        "phone": "0280000102", "open": time(10), "close": time(22),
        "image": "/images/branch-shibuya.jpg", "beds": 3, "special_course": "da_mat",
        "staff": (
            ("Đặng Thị Hương", "Female", 7), ("Bùi Anh Tuấn", "Male", 5),
            ("Hoàng Mỹ Linh", "Female", 4), ("Nguyễn Đức Huy", "Male", 6),
            ("Trương Khánh Vy", "Female", 3),
        ),
    },
    {
        "name": "An Nhiên - Phú Nhuận",
        "address": "78 đường Phan Xích Long, Thành phố Hồ Chí Minh",
        "phone": "0280000103", "open": time(9), "close": time(21),
        "image": "/images/branch-shinjuku.jpg", "beds": 4, "special_course": "co_vai_gay",
        "staff": (
            ("Huỳnh Ngọc Anh", "Female", 5), ("Đỗ Minh Khang", "Male", 7),
            ("Phan Thảo Nguyên", "Female", 4), ("Vũ Thành Đạt", "Male", 6),
            ("Lâm Bảo Trâm", "Female", 3),
        ),
    },
)

# Mỗi dịch vụ chính có nhiều người đủ chuyên môn; lịch làm việc và ngày nghỉ
# khác nhau giúp tạo cả khung giờ trống lẫn khung giờ thiếu nhân sự.
STAFF_COURSES = (
    ("toan_than", "tinh_dau", "ngam_chan"),
    ("goi_dau", "massage_chan", "dap_mat_na"),
    ("toan_than", "goi_dau", "special_course", "dap_mat_na"),
    ("tinh_dau", "massage_chan", "special_course", "ngam_chan"),
    ("toan_than", "goi_dau", "massage_chan", "tinh_dau", "special_course", "ngam_chan", "dap_mat_na"),
)
# 13 portraits for 15 staff; the other two fall back to the initials avatar.
STAFF_PHOTOS = {
    "Trần Minh Quân": "staff-m1", "Phạm Quốc Bảo": "staff-m2",
    "Bùi Anh Tuấn": "staff-m3", "Đỗ Minh Khang": "staff-m4",
    "Nguyễn Thị Lan": "staff-f1", "Lê Thu Hà": "yuki",
    "Đặng Thị Hương": "staff-f3", "Hoàng Mỹ Linh": "staff-f4",
    "Huỳnh Ngọc Anh": "staff-f5", "Phan Thảo Nguyên": "staff-f6",
    "Trương Khánh Vy": "staff-f7", "Võ Ngọc Mai": "mei",
    "Lâm Bảo Trâm": "aoi",
}
STAFF_HOURS = ((time(9), time(17)), (time(10), time(18)),
               (time(13), time(21)), (time(12), time(20)), (time(11), time(19)))
STAFF_DAYS_OFF = ("Sunday", "Monday", "Tuesday", "Wednesday", "Thursday")


def ensure_shop(spec):
    shop = Shop.query.filter_by(phone_number=spec["phone"]).first()
    if shop is None:
        shop = Shop(name=spec["name"], address=spec["address"],
                    phone_number=spec["phone"], status="Open",
                    open_time=spec["open"], close_time=spec["close"])
        db.session.add(shop)
        db.session.flush()
    shop.name = spec["name"]
    shop.address = spec["address"]
    shop.open_time = spec["open"]
    shop.close_time = spec["close"]
    shop.image_url = spec["image"]
    shop.description = f"Không gian thư giãn tại {spec['name']}, phục vụ massage và chăm sóc sức khỏe."
    for number in range(1, spec["beds"] + 1):
        bed_name = f"Giường {number}"
        if Bed.query.filter_by(shop_id=shop.id, name=bed_name).first() is None:
            db.session.add(Bed(shop_id=shop.id, name=bed_name))
    return shop


def ensure_courses(shop, special_course):
    result = {}
    for key in (*COMMON_COURSES, special_course):
        name, kind, options = COURSES[key]
        course = Course.query.filter_by(shop_id=shop.id, name=name).first()
        if course is None:
            course = Course(shop_id=shop.id, name=name, course_type=kind)
            db.session.add(course)
        if not course.description:
            course.description = COURSE_DESCRIPTIONS[key]
        course.set_durations([{"duration": minutes, "price": price} for minutes, price in options])
        result[key] = course
    return result


def ensure_staff(spec, shop, courses, branch_index):
    for position, (name, gender, experience) in enumerate(spec["staff"]):
        number = branch_index * 5 + position + 1
        code = f"VI{number:03d}"
        staff = Therapist.query.filter_by(employee_code=code).first()
        if staff is None:
            staff = Therapist(employee_code=code, username=f"ktv_vi_{number:02d}",
                              shop_id=shop.id, name=name, gender=gender, status="active")
            staff.set_password("Demo123!")
            db.session.add(staff)
            db.session.flush()
        staff.name = name
        staff.gender = gender
        staff.shop_id = shop.id
        staff.experience_years = experience
        staff.languages = "Tiếng Việt"
        photo = STAFF_PHOTOS.get(name)
        staff.photo_url = f"/images/staff/{photo}.jpg" if photo else None
        keys = tuple(spec["special_course"] if key == "special_course" else key
                     for key in STAFF_COURSES[position])
        staff.qualified_courses = [courses[key] for key in keys]
        staff.specialties = ", ".join(COURSES[key][0] for key in keys if COURSES[key][1] == "main")
        staff.bio = f"Kỹ thuật viên có {experience} năm kinh nghiệm, chuyên {staff.specialties}."
        if staff.shifts.count() == 0:
            start, end = STAFF_HOURS[position]
            start = max(start, spec["open"])
            end = min(end, spec["close"])
            for day in DAYS:
                if day != STAFF_DAYS_OFF[position]:
                    db.session.add(TherapistShift(
                        therapist_id=staff.id, day_of_week=day,
                        start_time=start, end_time=end, effective_from=EFFECTIVE_FROM,
                    ))


def main():
    app = create_app("development")
    with app.app_context():
        if not inspect(db.engine).has_table("beds"):
            raise SystemExit("Hãy chạy lệnh nâng cấp cấu trúc cơ sở dữ liệu trước khi tạo dữ liệu mẫu.")
        for branch_index, spec in enumerate(SHOPS):
            shop = ensure_shop(spec)
            courses = ensure_courses(shop, spec["special_course"])
            db.session.flush()
            ensure_staff(spec, shop, courses, branch_index)
        if User.query.filter_by(username="admin").first() is None:
            admin = User(username="admin", role="admin")
            admin.set_password("admin123")
            db.session.add(admin)
        db.session.commit()
        from app.services import package_service
        package_service.ensure_weekly_seed_plans()
        print(f"Đã tạo dữ liệu mẫu: {Shop.query.count()} cửa hàng, "
              f"{Course.query.count()} dịch vụ, {Therapist.query.count()} kỹ thuật viên, "
              f"{Bed.query.count()} giường.")


if __name__ == "__main__":
    main()
