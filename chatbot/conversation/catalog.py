"""Shared validation of published catalog pricing options."""

from chatbot.models import CourseInfo


def valid_course_options(course: CourseInfo) -> list:
    options = course.durations or (
        [course] if course.duration is not None and course.price is not None else []
    )
    return [item for item in options if type(item.duration) is int and item.duration > 0
            and type(item.price) is int and item.price >= 0]
