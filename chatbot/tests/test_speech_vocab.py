from chatbot.conversation.speech_vocab import COMMAND_PHRASES, correct_transcript

TERMS = ["An Viên Thảo Điền", "Massage toàn thân", *COMMAND_PHRASES]


def test_misheard_branch_service_and_command_are_corrected():
    assert correct_transcript("Chi nhánh an viên thảo điện.", TERMS) == "Chi nhánh An Viên Thảo Điền."
    assert correct_transcript("Massage tổng thân 60 phút.", TERMS) == "Massage toàn thân 60 phút."
    assert correct_transcript("Xét nhận dịch vụ.", TERMS) == "xác nhận dịch vụ."
    assert correct_transcript("Xác nhận, dịch vụ.", TERMS) == "xác nhận dịch vụ."


def test_ordinary_speech_is_left_alone():
    text = "Tôi muốn đặt lịch vào ngày mai lúc 3 giờ chiều."
    assert correct_transcript(text, TERMS) == text
