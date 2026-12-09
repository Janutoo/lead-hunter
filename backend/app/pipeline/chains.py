"""Chain / brand detection from the name or an official URL on a chain's central domain."""

import re

from app.catalog.loader import DomainLists
from app.pipeline.normalize import fold


def detect_chain(name: str, urls: list[dict], domains: DomainLists) -> str | None:
    """Chain marker in the name ('... Affiliated by Meliá' -> 'affiliated by') or a chain URL.

    A melia.com URL returns 'melia.com'.
    """
    name_f = " " + re.sub(r"[^a-z0-9']+", " ", fold(name)) + " "
    for marker in domains.chain_name_markers:
        m = " " + re.sub(r"[^a-z0-9']+", " ", fold(marker)).strip() + " "
        if m.strip() and m in name_f:
            return marker
    for u in urls or []:
        host = (u.get("host") or "").lower()
        if u.get("kind") == "official" and any(
            host == d or host.endswith("." + d) for d in domains.chain_domains
        ):
            return host
    return None
