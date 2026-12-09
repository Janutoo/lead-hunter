from app.phone import national_digits, parse_phone, parse_phones, whatsapp_link
from app.pipeline.normalize import core_name, fold, normalize_name


def test_fold_keeps_letters_ascii():
    assert fold("Sarandë") == "sarande"
    assert fold("Kraków Łódź Żółć") == "krakow lodz zolc"
    assert fold("Gjirokastër Çardak") == "gjirokaster cardak"


def test_normalize_removes_legal_forms_and_punctuation():
    assert normalize_name("Budex Sp. z o.o.") == "budex"
    assert normalize_name("Alba-Tour SH.P.K.") == "alba tour"
    assert normalize_name("P.H.U. Kowalski & Syn") == "kowalski syn"


def test_core_name_strips_generic_words():
    assert core_name("Bar Restaurant Solanda") == "solanda"
    assert core_name("Restorant Piceri Abiori") == "abiori"
    # Falls back to the full name when everything is generic.
    assert core_name("Restaurant Bar") == "restaurant bar"


def test_parse_albanian_formats():
    for raw in ("+355 69 232 6766", "00355694412617", "069 232 6766", "0692326766"):
        info = parse_phone(raw, "AL")
        assert info is not None, raw
        assert info.e164.startswith("+3556")
        assert info.type in ("mobile", "fixed_or_mobile")


def test_parse_polish_and_multi_values():
    phones = parse_phones(["+48 13 432 10 00; 600 123 456", "600123456"], "PL")
    assert [p.e164 for p in phones] == ["+48134321000", "+48600123456"]


def test_invalid_numbers_rejected():
    assert parse_phone("12", "AL") is None
    assert parse_phone("brak", "PL") is None
    assert parse_phone("", "PL") is None


def test_whatsapp_link_digits_only_and_encoded():
    url = whatsapp_link("+355 69 232 6766", "Dzień dobry! Czy mogę?")
    assert url.startswith("https://wa.me/355692326766?text=")
    assert " " not in url and "Dzie%C5%84" in url


def test_national_digits():
    assert national_digits("+355692326766") == "692326766"
