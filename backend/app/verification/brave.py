"""Optional Brave Web Search API client.

Storage rule: Brave standard plans grant only transient use. Results are returned to the caller
in memory and never written to the database. Only our own HTTP verification of a candidate URL
(and that a search attempt happened) is persisted.
"""

import httpx

BRAVE_URL = "https://api.search.brave.com/res/v1/web/search"


class BraveError(Exception):
    pass


async def brave_search_urls(
    client: httpx.AsyncClient, api_key: str, query: str, country: str | None = None, count: int = 10
) -> list[str]:
    params = {"q": query, "count": count, "safesearch": "off", "text_decorations": "false"}
    if country:
        params["country"] = country.upper()
    resp = await client.get(
        BRAVE_URL,
        params=params,
        headers={"Accept": "application/json", "X-Subscription-Token": api_key},
        timeout=15,
    )
    if resp.status_code == 429:
        raise BraveError("Brave: przekroczony limit zapytań (429)")
    if resp.status_code == 422 and country:
        # Unsupported country code: retry worldwide.
        return await brave_search_urls(client, api_key, query, None, count)
    if resp.status_code != 200:
        raise BraveError(f"Brave HTTP {resp.status_code}")
    results = (resp.json().get("web") or {}).get("results") or []
    return [r["url"] for r in results if r.get("url")]
