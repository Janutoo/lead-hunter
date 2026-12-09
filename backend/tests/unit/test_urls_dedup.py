from app.pipeline.dedup import CANDIDATE, MATCH, NONE, MatchFacts, decide
from app.pipeline.normalize import core_name, normalize_name
from app.verification.urls import UrlClassifier, canonicalize_url, dedup_key_for_social


def test_canonicalize():
    assert canonicalize_url("www.Example.al/") == "http://example.al/"
    assert canonicalize_url("https://www.x.pl/menu/?utm_source=fb&id=2") == "https://x.pl/menu?id=2"
    assert canonicalize_url("mailto:a@b.pl") is None
    assert canonicalize_url("not a url") is None
    assert canonicalize_url("localhost") is None


def test_classifier(catalog):
    c = UrlClassifier(catalog.domains)
    assert c.classify("https://m.facebook.com/abc").kind == "social"
    assert c.classify("https://instagram.com/x").social_network == "instagram"
    assert c.classify("https://www.tripadvisor.com/Restaurant").kind == "directory"
    assert c.classify("https://myqrcode.mobi/qr/1").kind == "directory"
    site = c.classify("https://abc.wixsite.com/menu")
    assert site.kind == "official" and site.free_builder
    # Most specific wins: sites.google.com is a builder, google.com/maps a directory.
    assert c.classify("https://sites.google.com/view/x").free_builder
    assert c.classify("https://google.com/maps/place/x").kind == "directory"
    assert c.classify("https://restorantsolanda.com").kind == "official"


def test_social_keys():
    assert dedup_key_for_social("https://facebook.com/218310435222") == "facebook.com/218310435222"
    assert dedup_key_for_social("https://m.facebook.com/profile.php?id=99") == "facebook.com/99"
    assert (
        dedup_key_for_social("https://instagram.com/orange_beach/") == "instagram.com/orange_beach"
    )


def facts(name, lat=39.77, lon=20.0, **kw):
    return MatchFacts(name_norm=normalize_name(name), core=core_name(name), lat=lat, lon=lon, **kw)


def test_same_phone_similar_name_merges():
    a = facts("Bar Restaurant Solanda", phones={"+355699468750"})
    b = facts("Solanda", lat=39.7705, phones={"+355699468750"})
    assert decide(a, b)[0] == MATCH


def test_same_phone_different_names_is_only_candidate():
    a = facts("Hotel Solanda", phones={"+355699468750"})
    b = facts("Boat Tours Ksamil", phones={"+355699468750"})
    assert decide(a, b)[0] == CANDIDATE


def test_geo_name_rules():
    a = facts("Piceri Brisol")
    assert decide(a, facts("Piceri Brisol", lat=39.7703))[0] == MATCH  # ~33 m
    assert decide(a, facts("Brisol", lat=39.7703))[0] == MATCH  # generic word stripped
    assert decide(a, facts("Piceri Brisol", lat=39.7720))[0] == CANDIDATE  # ~220 m
    assert decide(a, facts("Piceri Brisol", lat=39.80))[0] == NONE  # 3 km
    assert decide(a, facts("Sunset", lat=39.7701))[0] == NONE


def test_similar_but_different_names_nearby_not_merged():
    a = facts("Bella Vista")
    b = facts("Bella Napoli", lat=39.7702)
    assert decide(a, b)[0] != MATCH


def test_chain_branches_not_merged():
    a = facts("Pizza Hut", brand="Pizza Hut")
    b = facts("Pizza Hut", lat=39.775, brand="Pizza Hut")
    assert decide(a, b)[0] == NONE


def test_place_words_and_subset_rule():
    from app.pipeline.normalize import register_place_words

    register_place_words(["Ksamil"])
    a = facts("Lime Restaurant & Cocktail Bar Ksamil")
    assert decide(a, facts("Lime Restaurant & Cocktail Bar", lat=39.77005))[0] == MATCH
    m = facts("Këndra")
    assert decide(m, facts("Këndra Traditional Albanian Cuisine", lat=39.77015))[0] == MATCH
    museum = facts("Museum Albanian Authentic Restaurant")
    assert (
        decide(museum, facts("Museum Restaurant - Authentic Albanian Cuisine", lat=39.77008))[0]
        == MATCH
    )
    # Subset rule needs proximity (≤30 m) and a distinctive shorter name.
    assert decide(facts("Kostelani"), facts("Laguna Kostelani", lat=39.77055))[0] == CANDIDATE
    assert decide(facts("Traditional House"), facts("Family traditional", lat=39.77012))[0] != MATCH


def test_bundled_catalog_is_poland_only():
    from app.catalog.loader import load_catalog

    cat = load_catalog()
    assert list(cat.countries) == ["PL"]
    assert {loc.country for loc in cat.locations.values()} == {"PL"}
