"""Free domain probing: guess likely domains from the business name and check them safely."""

from app.pipeline.normalize import GENERIC_WORDS, core_tokens, fold, normalize_name

# Business-type words that small businesses put in their domain ("marlenhotel", "hotelvento"),
# with local spelling variants ("restorant" vs "restaurant", "vila" vs "villa").
_TYPE_WORDS = {
    "hotel": ["hotel"],
    "hotell": ["hotel", "hotell"],
    "restorant": ["restorant", "restaurant"],
    "restaurant": ["restaurant", "restorant"],
    "ristorante": ["ristorante"],
    "restauracja": ["restauracja"],
    "vila": ["vila", "villa"],
    "villa": ["villa", "vila"],
    "piceri": ["piceri", "pizzeria"],
    "pizzeria": ["pizzeria", "piceri"],
    "pizza": ["pizza"],
    "bar": ["bar"],
    "taverna": ["taverna"],
    "apartments": ["apartments"],
    "apartamenty": ["apartamenty"],
    "guesthouse": ["guesthouse"],
    "hostel": ["hostel"],
    "resort": ["resort"],
    "pensjonat": ["pensjonat"],
    "kafe": ["kafe", "cafe"],
    "cafe": ["cafe"],
}


def _city_slugs(city: str | None, aliases: list[str]) -> list[str]:
    out: list[str] = []
    for c in [city, *aliases]:
        if not c:
            continue
        slug = "".join(fold(c).split())
        if slug and slug.isascii() and slug not in out:
            out.append(slug)
    return out[:2]


def _type_words(full: list[str]) -> list[str]:
    types: list[str] = []
    for t in full:
        types += [v for v in _TYPE_WORDS.get(t, []) if v not in types]
    return types


def _name_variants(
    core: list[str], full: list[str], types: list[str], cities: list[str]
) -> list[str]:
    """Domain labels in plausibility order: the distinctive core, core + type word, the full
    name, then core + town."""
    variants: list[str] = []

    def add(v: str) -> None:
        v = v.strip("-")
        if len(v.replace("-", "")) >= 4 and v not in variants:
            variants.append(v)

    joined = "".join(core)
    if core:
        add(joined)
        if len(core) > 1:
            add("-".join(core))
        for t in types[:2]:
            add(core[0] + t)
            add(t + core[0])
            if len(core) > 1:
                add(joined + t)
    if full and full != core:
        add("".join(full))
        if len(full) > 1:
            add("-".join(full))
    for c in cities if core else []:
        if c not in joined:
            add(joined + c)
            add(joined + "-" + c)
    return variants


def candidate_domains(
    name: str,
    city: str | None,
    tlds: list[str],
    max_n: int = 12,
    city_aliases: list[str] | None = None,
) -> list[str]:
    core = core_tokens(name)
    full = normalize_name(name).split()
    variants = _name_variants(core, full, _type_words(full), _city_slugs(city, city_aliases or []))
    local = [t for t in tlds if t != "com"]
    primary, secondary = local[:1], local[1:]
    domains: list[str] = []
    for i, v in enumerate(variants):
        bare = v.replace("-", "")
        domains += [f"{v}.{tld}" for tld in primary]
        # Very short generic cores on .com are almost always someone else's site.
        if "com" in tlds and len(bare) >= 6 and not (core and bare in GENERIC_WORDS):
            domains.append(f"{v}.com")
        if i < 2:
            domains += [f"{v}.{tld}" for tld in secondary]
    return list(dict.fromkeys(domains))[:max_n]
