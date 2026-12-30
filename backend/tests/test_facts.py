from app.facts import check_answer
from app.kb import load_sections

S = load_sections()
FEES, WEEK, CURRICULUM = "S10", "S12", "S13"
STANDARD = "AI FDE Accelerator (Standard) | Engineers with 1 to 8 years of experience moving into AI and FDE roles | ₹20,060 incl. GST (₹17,000 + 18% GST)"


def ok(answer, *evidence):
    return check_answer(answer, list(evidence), S) == []


def test_correct_fee_passes():
    assert ok("The Standard plan is **₹20,060** including GST.", (FEES, STANDARD))


def test_indian_digit_grouping_and_plain_digits_match():
    assert ok("It costs ₹20060.", (FEES, STANDARD))


def test_wrong_fee_fails():
    assert not ok("The Standard plan is ₹19,999.", (FEES, STANDARD))


def test_fee_of_another_programme_in_the_same_section_fails():
    assert "₹25,000" in S[FEES].text
    assert not ok("The Standard plan is ₹25,000.", (FEES, STANDARD))


def test_invented_quote_and_unknown_section_fail():
    assert not ok("Yes.", (FEES, "We offer a full refund within a week"))
    assert not ok("Yes.", ("S99", "anything"))
    assert not ok("Yes.")


def test_dates():
    quote = ("S11", "18 Jan to 26 Feb 2027 6 weeks, live")
    assert ok("It starts on January 18, 2027 and runs for six weeks.", quote)
    assert not ok("It starts on 18 March 2027.", quote)
    assert not ok("It runs for eight weeks.", quote)


def test_may_as_a_verb_is_not_a_month():
    assert ok("You may find it useful. The fee is ₹20,060.", (FEES, STANDARD))


def test_times_and_numbered_lists():
    quote = ("S12", "Mon to Fri, 9 to 10 PM IST")
    assert ok("1. Live sessions run 9:00 to 10:00 PM IST\n2. They are on weekdays", quote)
    assert not ok("Live sessions start at 8 PM.", quote)


def test_links_and_emails_must_be_quoted():
    quote = ("S5", "support@alumnx.com")
    assert ok("Write to support@alumnx.com.", quote)
    assert not ok("Write to help@alumnx.com.", quote)
    assert not ok("Apply at alumnx.com/apply.", quote)


def test_a_wrong_figure_from_the_user_may_only_be_denied():
    asked = "Is it 12 weeks and does it cost 50,000?"
    quotes = [("S11", "18 Jan to 26 Feb 2027 6 weeks, live"), (FEES, STANDARD)]
    assert check_answer("It is **6 weeks**, not 12 weeks. It costs ₹20,060, not ₹50,000.", quotes, S, asked) == []
    assert check_answer("Yes, it is 12 weeks.", quotes, S, asked)
    assert check_answer("It costs 50,000.", quotes, S, asked)
    assert check_answer("It is 6 weeks, not 9 weeks.", quotes, S, asked)  # the user never said 9
