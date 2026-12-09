"""Message drafts without AI: short, factual templates built only from verified fields.

The website sentence is chosen by code from the verification result, never by guessing:
missing website -> "couldn't find", dead site -> "doesn't seem to open", found -> neutral.
Drafts are for human review; nothing is ever sent automatically.
"""

from dataclasses import dataclass

from app.catalog.loader import Catalog
from app.config import get_settings
from app.models import Business
from app.verification.state import website_state

LANGUAGES = {
    "pl": "Polski",
    "en": "English",
    "sq": "Shqip",
    "it": "Italiano",
    "hr": "Hrvatski",
    "el": "Ελληνικά",
}
TEMPLATE_LANGUAGES = ("pl", "en", "sq", "it")

FOOD = {"restaurants", "traditional_restaurants", "beach_bars", "cafes", "bars"}
LODGING = {"hotels", "guesthouses", "apartments"}
TOURISM = {"tour_operators", "boat_rental", "car_rental", "diving", "tourist_services"}


def business_kind(category_key: str | None) -> str:
    if category_key in FOOD:
        return "food"
    if category_key in LODGING:
        return "lodging"
    if category_key in TOURISM:
        return "tourism"
    return "services"


def website_situation(b: Business) -> str:
    state = website_state(b)["key"]
    if state == "confirmed":
        return "found"
    if state == "dead":
        return "dead"
    if state in ("social_only", "not_found"):
        return "missing"
    return "unknown"


T = {
    "pl": {
        "hello": "Dzień dobry!",
        "missing": "Piszę w sprawie {name} ({city}). Nie udało mi się znaleźć oficjalnej strony "
        "internetowej firmy.",
        "dead": "Piszę w sprawie {name} ({city}). Strona internetowa podana w sieci obecnie się "
        "nie otwiera.",
        "found": "Piszę w sprawie {name} ({city}).",
        "unknown": "Piszę w sprawie {name} ({city}).",
        "me": "Prowadzę {sender} – studio, które tworzy strony internetowe dla {who}.",
        "who": {
            "food": "restauracji i lokali gastronomicznych",
            "lodging": "hoteli i obiektów noclegowych",
            "tourism": "firm turystycznych",
            "services": "lokalnych firm usługowych",
        },
        "value": {
            "food": "Prosta strona z menu, lokalizacją i zdjęciami może ułatwić gościom "
            "znalezienie lokalu.",
            "lodging": "Prosta strona z pokojami, zdjęciami i bezpośrednim kontaktem może "
            "ułatwić gościom rezerwację.",
            "tourism": "Prosta strona z ofertą, cenami i kontaktem może ułatwić klientom "
            "rezerwację.",
            "services": "Prosta strona z ofertą, realizacjami i danymi kontaktowymi może "
            "ułatwić klientom kontakt.",
        },
        "value_found": "Jeśli kiedyś będą Państwo rozważać odświeżenie strony, chętnie pokażę "
        "propozycję.",
        "ask": "Czy chcieliby Państwo zobaczyć bezpłatny projekt koncepcyjny?",
    },
    "en": {
        "hello": "Hello!",
        "missing": "I came across {name} in {city} and couldn't find an official website.",
        "dead": "I came across {name} in {city} and noticed the website listed online doesn't "
        "seem to open at the moment.",
        "found": "I came across {name} in {city}.",
        "unknown": "I came across {name} in {city}.",
        "me": "I run {sender}, a studio creating websites for {who}.",
        "who": {
            "food": "restaurants and hospitality businesses",
            "lodging": "hotels and guest accommodation",
            "tourism": "tourism businesses",
            "services": "local service companies",
        },
        "value": {
            "food": "A simple multilingual website with your menu, location and photos "
            "could help visitors find you.",
            "lodging": "A simple multilingual website with your rooms, photos and a direct "
            "booking contact could help guests reach you.",
            "tourism": "A simple multilingual website with your offer, prices and contact "
            "details could make booking easier.",
            "services": "A simple website with your services, past projects and contact "
            "details could help customers reach you.",
        },
        "value_found": "If you ever consider refreshing your website, I'd be happy to show you a "
        "concept.",
        "ask": "Would you be interested in seeing a free website concept for {name}?",
    },
    "sq": {
        "hello": "Përshëndetje!",
        "missing": "Pashë {name} në {city} dhe nuk arrita të gjej një faqe zyrtare interneti.",
        "dead": "Pashë {name} në {city} dhe vura re që faqja e internetit që shfaqet online nuk "
        "po hapet për momentin.",
        "found": "Pashë {name} në {city}.",
        "unknown": "Pashë {name} në {city}.",
        "me": "Unë drejtoj {sender}, një studio që krijon faqe interneti për {who}.",
        "who": {
            "food": "restorante dhe lokale",
            "lodging": "hotele dhe akomodime",
            "tourism": "biznese turistike",
            "services": "biznese lokale shërbimesh",
        },
        "value": {
            "food": "Një faqe e thjeshtë në disa gjuhë, me menunë, vendndodhjen dhe fotot, "
            "mund t'i ndihmojë vizitorët t'ju gjejnë.",
            "lodging": "Një faqe e thjeshtë në disa gjuhë, me dhomat, fotot dhe kontakt të "
            "drejtpërdrejtë për rezervime, mund t'i ndihmojë mysafirët.",
            "tourism": "Një faqe e thjeshtë në disa gjuhë, me ofertën, çmimet dhe kontaktin, "
            "mund t'i lehtësojë rezervimet.",
            "services": "Një faqe e thjeshtë me shërbimet, punët e realizuara dhe kontaktin "
            "mund t'i ndihmojë klientët t'ju gjejnë.",
        },
        "value_found": "Nëse ndonjëherë mendoni ta rifreskoni faqen, do të isha i lumtur t'ju "
        "tregoja një propozim.",
        "ask": "A do t'ju interesonte të shihni një koncept falas për {name}?",
    },
    "it": {
        "hello": "Buongiorno!",
        "missing": "Ho visto {name} a {city} e non sono riuscito a trovare un sito web ufficiale.",
        "dead": "Ho visto {name} a {city} e ho notato che il sito indicato online al momento non "
        "si apre.",
        "found": "Ho visto {name} a {city}.",
        "unknown": "Ho visto {name} a {city}.",
        "me": "Gestisco {sender}, uno studio che crea siti web per {who}.",
        "who": {
            "food": "ristoranti e locali",
            "lodging": "hotel e strutture ricettive",
            "tourism": "attività turistiche",
            "services": "aziende di servizi locali",
        },
        "value": {
            "food": "Un sito semplice e multilingue con menu, posizione e foto potrebbe "
            "aiutare i visitatori a trovarvi.",
            "lodging": "Un sito semplice e multilingue con camere, foto e contatto diretto "
            "per le prenotazioni potrebbe aiutare gli ospiti.",
            "tourism": "Un sito semplice e multilingue con offerta, prezzi e contatti "
            "potrebbe facilitare le prenotazioni.",
            "services": "Un sito semplice con servizi, lavori realizzati e contatti potrebbe "
            "aiutare i clienti a trovarvi.",
        },
        "value_found": "Se un giorno pensaste di rinnovare il sito, sarei felice di mostrarvi una "
        "proposta.",
        "ask": "Vi interesserebbe vedere un concept gratuito per {name}?",
    },
}


@dataclass
class Draft:
    language: str
    body: str
    source: str  # template | ai
    note: str | None = None


def suggested_languages(b: Business, catalog: Catalog) -> list[str]:
    country = catalog.countries.get(b.country_code)
    langs = list(country.message_languages) if country else ["en"]
    if "en" not in langs:
        langs.append("en")
    return langs


def template_draft(b: Business, language: str) -> Draft:
    lang = language if language in T else "en"
    t = T[lang]
    kind = business_kind(b.category_key)
    situation = website_situation(b)
    ctx = {"name": b.name, "city": b.city or ""}
    parts = [
        t["hello"],
        t[situation].format(**ctx),
        t["me"].format(who=t["who"][kind], sender=get_settings().sender_name),
    ]
    if situation == "found":
        parts.append(t["value_found"])
    else:
        parts.append(t["value"][kind])
        parts.append(t["ask"].format(**ctx))
    note = None
    if lang != language:
        note = f"Brak szablonu dla języka '{language}' – użyto angielskiego. Pełne wsparcie: AI."
    elif lang == "sq":
        note = "Szablon albański – przed wysłaniem przeczytaj go uważnie."
    return Draft(
        language=lang,
        body=" ".join(parts[:2]) + "\n\n" + " ".join(parts[2:]),
        source="template",
        note=note,
    )
