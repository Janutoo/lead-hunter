# Źródła danych

Stan na 2026-10-16. Liczby zmierzono na prawdziwych danych.

| Źródło | Rola | Koszt | Przechowywanie |
|---|---|---|---|
| OpenStreetMap (Overpass API) | podstawowe | darmowe, publiczne serwery bez gwarancji dostępności | dozwolone (ODbL), wymagane przypisanie |
| Overture Maps Places | podstawowe | darmowe (pliki GeoParquet na S3) | dozwolone (CDLA-Permissive-2.0 / Apache-2.0 zależnie od źródła) |
| Google Places API (New) | opcjonalne, podgląd na żywo | darmowy limit ok. 1 000 zapytań Enterprise/mies., potem ok. 35 USD/1 000 | **tylko `place_id`**, reszta nie może być zapisywana |
| Brave Search API | opcjonalne, weryfikacja stron | 5 USD/1 000 zapytań, 5 USD kredytu miesięcznie | standardowe plany: **tylko użycie bieżące** |
| Brave Place Search | opcjonalne, podgląd na żywo | jak wyżej | jak wyżej |

Google Custom Search zostanie wyłączony 2027-01-01, a Bing Search API wycofano 2025-08-11. Nie są używane.

## Pokrycie (pomiar 2026-10-16)

| Obszar / branża | OSM | Overture | Telefon (Overture) | Strona (Overture) | Social (Overture) |
|---|---|---|---|---|---|
| Restauracje, bary, kawiarnie (miasto turystyczne) | 115 | 123 | 89% | 29% | 100% |
| Hotele i apartamenty (miasto turystyczne) | 136 | 388 | 93% | 53% | 99% |
| Budownictwo i usługi domowe (średnie miasto) | 16 | 91 | 100% | 77% | 92% |

Wnioski:
- Overture dla małych firm pochodzi głównie z Meta (strony na Facebooku). Ma telefony
  i profile społecznościowe, czyli dokładnie to, czego potrzeba do znalezienia firm „tylko z Facebookiem”.
- OSM jest słaby dla polskich usług lokalnych, ale dobry jako drugie, niezależne potwierdzenie.
- Po deduplikacji restauracje z jednego miasta dały 139 unikalnych firm (26 rekordów połączono między źródłami).

## Overpass – zasady użycia

- Maks. jedno zapytanie naraz, co najmniej 5 s odstępu, dzienny limit `OVERPASS_DAILY_BUDGET` (domyślnie 150).
- Identyfikujący User-Agent, pamięć podręczna odpowiedzi na 7 dni.
- Kilka serwerów z przełączaniem. 2026-10-16 `overpass.private.coffee` zwracał HTTP 500, więc
  domyślnie pierwszy jest `overpass-api.de`.
- Gdy wszystkie serwery zawiodą, dany fragment zadania kończy się błędem, reszta zadania trwa,
  a status to „Zakończone częściowo” z opcją „Wznów pozostałe”.
- Ścieżka rozwoju: lokalne wyciągi Geofabrik (`OSM_PROVIDER=extract`) albo własny serwer Overpass na VPS.

## Overture – sposób pobierania

Przy pierwszym wyszukiwaniu w danym mieście pobierany jest wycinek danych (promień + 1,5 km) z
publicznego wydania na S3 do lokalnego pliku Parquet. Pobranie jednego miasta trwa zwykle kilka sekund do minuty.
Kolejne wyszukiwania działają lokalnie w milisekundach. Wycinek odświeża się, gdy pojawi się nowe
wydanie (co miesiąc). Mapowanie branż korzysta z `taxonomy.hierarchy`, bo pole `categories` usunięto
we wrześniu 2026.
