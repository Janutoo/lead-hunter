"""AI drafting built on a strict fact sheet: the model only sees what we actually know."""

import json

from sqlalchemy.orm import Session

from app.ai.anthropic_provider import AnthropicProvider
from app.ai.base import (
    AIError,
    AIProvider,
    AIResult,
    month_cost,
    provider_ready,
    record_usage,
    resolve_purpose,
)
from app.ai.openai_compat import BASE_URLS, OpenAICompatProvider
from app.catalog.loader import Catalog
from app.config import Settings, get_settings
from app.i18n import current_lang
from app.messages import LANGUAGES, business_kind, website_situation
from app.models import Business

PROMPT_VERSION = "2026-10-16.1"

_WEBSITE_RULE = {
    "missing": "We could not find an official website. You may say you couldn't find one. "
    "Never state that the business has no website.",
    "dead": "The website listed for the business online does not seem to open at the moment. "
    "You may mention that politely; do not speculate why.",
    "found": "The business has a website. Do not criticise it and do not claim it is outdated; "
    "offer a concept only if they ever consider a refresh.",
    "unknown": "We do not know whether the business has a website. Do not mention websites "
    "existing or missing.",
}

_KIND_EN = {
    "food": "restaurant / food & drink venue",
    "lodging": "accommodation (hotel, guesthouse or apartments)",
    "tourism": "tourism service",
    "services": "local service company",
}


def fact_sheet(b: Business, catalog: Catalog) -> dict:
    country = catalog.countries.get(b.country_code)
    industry = catalog.industries.get(b.category_key or "")
    return {
        "business_name": b.name,
        "city": b.city,
        "country": country.name_local if country else b.country_code,
        "business_type": _KIND_EN[business_kind(b.category_key)],
        "industry_label_pl": industry.label_pl if industry else None,
        "website_situation": website_situation(b),
        "has_social_media_profile": sorted((b.socials or {}).keys()),
        "has_public_phone": bool(b.phone_e164),
        "sender": f"{get_settings().sender_name} – a small studio that designs and builds websites",
    }


def draft_prompts(facts: dict, language: str) -> tuple[str, str]:
    lang_name = LANGUAGES.get(language, "English")
    system = f"""You write first-contact WhatsApp messages for {facts["sender"]}.
A human will read, edit and decide whether to send every message. Write in {lang_name}.

Hard rules:
- Use ONLY the facts in the fact sheet. Never invent compliments, reviews, ratings, history,
  dishes, owners' names, visits, research, statistics or results.
- {_WEBSITE_RULE[facts["website_situation"]]}
- No false familiarity ("I love your place", "as a regular"), no flattery, no urgency,
  no guarantees ("more customers"), no marketing clichés, no emojis, no links, no hashtags.
- Introduce the sender (see fact sheet) in one short sentence.
- Say in one sentence what a simple website could include for this type of business
  (e.g. menu, location, photos, contact; for accommodation rooms and booking contact) – as a
  possibility, not a promise.
- End with exactly one low-pressure question (e.g. whether they would like to see a free concept).
- At most 80 words, 2–3 short paragraphs, natural tone of a real person writing on WhatsApp.
- Output only the message text, nothing else."""
    user = "Fact sheet:\n" + json.dumps(facts, ensure_ascii=False, indent=2)
    return system, user


OFFER_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "reasons": {"type": "array", "items": {"type": "string"}},
        "website_type": {"type": "string"},
        "sections": {"type": "array", "items": {"type": "string"}},
        "languages": {"type": "array", "items": {"type": "string"}},
        "features": {"type": "array", "items": {"type": "string"}},
        "intro_message": {"type": "string"},
        "proposal_outline": {"type": "array", "items": {"type": "string"}},
        "to_verify": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "summary",
        "reasons",
        "website_type",
        "sections",
        "languages",
        "features",
        "intro_message",
        "proposal_outline",
        "to_verify",
    ],
    "additionalProperties": False,
}


def offer_prompts(facts: dict, language: str) -> tuple[str, str]:
    lang_name = LANGUAGES.get(language, "English")
    ui_name = "Polish" if current_lang() == "pl" else "English"  # the user reads the offer
    system = f"""You help {facts["sender"]} prepare a website proposal for one business.
Write every field in {ui_name}, except "intro_message", which must be in {lang_name}.

Rules:
- Base everything on the fact sheet only. Do not describe the business's quality, popularity,
  reviews, history or offer – we have no such data. Phrase reasons conditionally
  ("może pomóc", "warto rozważyć").
- {_WEBSITE_RULE[facts["website_situation"]]}
- "languages": suggest website language versions that fit the country and likely visitors
  (e.g. the local language plus English where tourists are likely; justify each one).
- "sections" and "features": concrete, realistic for a small business (e.g. menu, gallery,
  map and directions, opening hours, contact/WhatsApp button, reservation or booking link).
- "intro_message": short WhatsApp first message (max 80 words, one question, no links,
  no flattery, no invented facts).
- "proposal_outline": 4–7 steps of a simple offer (scope, content, timeline, next step) –
  no prices.
- "to_verify": what the user must check manually before contacting (e.g. whether an official
  website exists after all, whether the phone uses WhatsApp, opening season)."""
    user = "Fact sheet:\n" + json.dumps(facts, ensure_ascii=False, indent=2)
    return system, user


def get_provider(settings: Settings, provider: str) -> AIProvider:
    ok, reason = provider_ready(settings, provider)
    if not ok:
        raise AIError(f"Dostawca AI nie jest skonfigurowany: {reason}")
    if provider == "anthropic":
        return AnthropicProvider(settings.anthropic_api_key.get_secret_value())
    if provider == "ollama":
        return OpenAICompatProvider("ollama", None, settings.ollama_base_url)
    key = settings.openai_api_key if provider == "openai" else settings.openrouter_api_key
    return OpenAICompatProvider(
        provider, key.get_secret_value() if key else None, BASE_URLS.get(provider)
    )


async def generate(
    session: Session, settings: Settings, catalog: Catalog, b: Business, purpose: str, language: str
) -> tuple[AIResult, float | None, dict]:
    budget = settings.ai_monthly_budget_usd
    if budget is not None and month_cost(session) >= budget:
        raise AIError(f"Osiągnięto miesięczny budżet AI ({budget:.2f} USD)")
    cfg = resolve_purpose(session, settings, purpose)
    provider = get_provider(settings, cfg.provider)
    if not cfg.model:
        raise AIError("Nie ustawiono modelu AI dla tego zastosowania")
    facts = fact_sheet(b, catalog)
    if purpose == "draft":
        system, user = draft_prompts(facts, language)
        result = await provider.generate(
            model=cfg.model, system=system, user=user, max_tokens=4000, purpose=purpose
        )
    else:
        system, user = offer_prompts(facts, language)
        result = await provider.generate(
            model=cfg.model,
            system=system,
            user=user,
            max_tokens=8000,
            purpose=purpose,
            json_schema=OFFER_SCHEMA,
        )
    cost = record_usage(session, result, purpose, b.id)
    return result, cost, facts
