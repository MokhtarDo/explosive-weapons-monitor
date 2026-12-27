"""قواعد المراجعة: الأرقام المكتوبة بالحروف، المصدر المحجوب، وتوسيع قاعدة التكرار."""
import sqlite3

from extract.dedupe import figures_compatible, is_duplicate
from extract.fields import _KILLED_EN_WORDS, _INJURED_EN_WORDS, _first_word_number
from extract.normalize import normalize
from extract.verify_incident import _number_ok, _verify_from_snippet


def test_word_number_before_noun():
    t = normalize("Two women killed from intercepted Huthi missile over Riyadh region")
    assert _first_word_number(_KILLED_EN_WORDS, t) == 2


def test_word_number_plain():
    t = normalize("The bodies of two people killed in the attack were recovered.")
    assert _first_word_number(_KILLED_EN_WORDS, t) == 2


def test_word_number_injured():
    t = normalize("three children were wounded in the strike")
    assert _first_word_number(_INJURED_EN_WORDS, t) == 3


def test_number_ok_accepts_word_form():
    assert _number_ok(2, "Two women killed in Riyadh")
    assert _number_ok(24, "24 people wounded")
    assert not _number_ok(5, "Two women killed in Riyadh")


def test_blocked_source_marked_not_dropped():
    rec = {"title": "غارات على مستودع ذخيرة في صنعاء ومقتل 3",
           "country": "اليمن", "location": "صنعاء", "killed": 3, "injured": 7,
           "description": "غارة جوية على مستودع ذخيرة في صنعاء أسفرت عن مقتل 3 وإصابة 7"}
    out = _verify_from_snippet(rec, 403)
    assert out["status"] == "source_blocked"
    assert out["corrections"] == {}


def test_blocked_source_strips_unbacked_number():
    rec = {"title": "قصف مدفعي على قرية",
           "country": "سوريا", "location": "قرية", "killed": 5,
           "description": "قصف مدفعي استهدف قرية وألحق أضرارا بالمباني"}
    out = _verify_from_snippet(rec, 403)
    assert out["corrections"].get("killed") is None


def test_blocked_source_needs_review_when_snippet_empty():
    out = _verify_from_snippet({"title": "خبر"}, 403)
    assert out["status"] == "needs_review"


def test_figures_compatible_partial():
    assert figures_compatible((2, None), (2, 24))
    assert figures_compatible((None, 24), (2, 24))
    assert figures_compatible((None, None), (None, None)) is False


def test_figures_incompatible_when_conflict():
    assert not figures_compatible((13, None), (11, None))
    assert not figures_compatible((None, 60), (None, 24))


def test_same_day_same_place_partial_merge():
    a = {"date": "2026-12-27", "country_code": "SA", "location": "الرياض",
         "killed": None, "injured": 24, "title": "إصابات في الرياض", "url": "https://a.example/1"}
    b = {"date": "2026-12-27", "country_code": "SA", "location": "الرياض",
         "killed": 2, "injured": 24, "title": "2 killed, 24 hurt in Riyadh", "url": "https://b.example/2"}
    assert is_duplicate(a, b)


def test_same_place_different_toll_not_merged():
    a = {"date": "2026-12-27", "country_code": "SA", "location": "الرياض",
         "killed": None, "injured": 60, "title": "إصابات في الرياض", "url": "https://a.example/1"}
    b = {"date": "2026-12-27", "country_code": "SA", "location": "الرياض",
         "killed": 2, "injured": 24, "title": "2 killed, 24 hurt in Riyadh", "url": "https://b.example/2"}
    assert not is_duplicate(a, b)
