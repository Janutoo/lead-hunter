# Zgodność: licencje, przechowywanie danych, kontakt

To nie jest porada prawna. Przed kampanią kontaktów skonsultuj się z prawnikiem.

## Co zapisujemy

| Dane | Zapis | Podstawa |
|---|---|---|
| OpenStreetMap | tak | ODbL 1.0. Wymagane przypisanie „© OpenStreetMap contributors”. Udostępnienie publiczne bazy pochodnej uruchamia share-alike. |
| Overture Maps | tak | CDLA-Permissive-2.0 / Apache-2.0 zależnie od źródła; przypisanie w eksporcie (arkusz „Źródła i licencje”). |
| Google Places | **tylko `place_id`** (+ data sprawdzenia, nasza metryka użycia) | Warunki Google Maps Platform zabraniają przechowywania innych treści. Szerokość/długość tylko do 30 dni (nie korzystamy). Szczegóły niżej. |
| Brave Search / Place Search | **nic z odpowiedzi API** | Standardowe plany dają prawo tylko do użycia bieżącego. Wyniki są w pamięci w czasie jednego sprawdzenia. |
| Własna weryfikacja strony | tak | To nasza obserwacja: pobraliśmy stronę i sprawdziliśmy nazwę i telefon. |

**Strona znaleziona przez Brave.** Zapisujemy wyłącznie wynik naszego własnego pobrania (adres,
kod HTTP, czy nazwa lub telefon są na stronie). Traktujemy to jako własną obserwację, ale to decyzja
interpretacyjna. `STRICT_PROVIDER_STORAGE=true` wyłącza nawet to i zapisuje tylko status. Jeśli
warunki Twojego planu Brave mówią inaczej, włącz tryb ścisły.

## Google Places: przepływ danych (Weryfikacja stron 2.0)

Sprawdzenie w Google uruchamia wyłącznie użytkownik: dla jednej firmy albo dla zaznaczonych
(maks. 25 naraz, z podglądem kosztu). Nigdy w zadaniach wyszukiwania ani automatyzacjach.

```
Użytkownik: „Sprawdź w Google”
  │
  ├─ limit miesięczny osobno dla każdego SKU (Text Search Pro 4 500, Place Details Enterprise 900)
  │    brak klucza → 409, wyczerpany limit → 429, błąd Google → 502; w każdym przypadku bez zmian w bazie
  │
  ├─ Text Search (New), maska: id, displayName, formattedAddress, location, types, primaryType,
  │  businessStatus, googleMapsUri        [pomijane, gdy place_id jest już zapisany]
  │    └─ dopasowanie tożsamości (nazwa, odległość, rodzaj, ulica, nazwy ogólne):
  │       pewne → dalej | niejednoznaczne → lista do wyboru | brak → koniec
  │
  ├─ Place Details (New), maska: id, websiteUri, internationalPhoneNumber, googleMapsUri,
  │  businessStatus                        [tylko dla pewnego albo wybranego miejsca]
  │
  ├─ websiteUri: brak → „Google nie podaje strony”; profil FB/Booking → „profil”;
  │  własna strona → NASZE pobranie przez SafeFetcher (ochrona SSRF bez zmian)
  │
  └─ odpowiedź do przeglądarki (jednorazowo, z oznaczeniem „Dane: Google Maps”)

Zapisywane:   place_id; google_checked_at; wiersz verification_attempts (metoda, czas, BEZ wyniku);
              aktywność „Sprawdzono w Google” (bez wyniku); liczniki użycia SKU.
Niezapisywane: nazwa, adres, współrzędne, typy, status, link Maps, websiteUri, telefon z Google,
              a także wynik NASZEGO sprawdzenia strony wskazanej przez Google (URL pochodzi
              z Google, a nie ustaliliśmy, że zapis wyniku pochodnego jest dozwolony).
```

**Trwała zmiana tylko decyzją użytkownika.** Po obejrzeniu wyniku użytkownik może zapisać
weryfikację ręczną („ma stronę”, „tylko social media”, „brak strony”) ze źródłem „Google Maps”. To
jego własna decyzja. Zapisujemy werdykt, źródło, datę i notatkę, **bez adresu strony z Google**.
Status, wynik i adres strony leada nie zmieniają się samym sprawdzeniem w Google.

**Założenia.** Rozliczenie w EEA. Tekstu warunków EEA nie udało się pobrać, dlatego stosujemy
ostrzejszą, globalną zasadę: przechowywany jest tylko `place_id`. Ceny w podglądzie kosztu są
orientacyjne (Text Search Pro ok. 32 USD/1000 po 5 000 darmowych, Place Details Enterprise ok.
20 USD/1000 po 1 000 darmowych) i trzeba je sprawdzić w konsoli Google Cloud.

**Stan testów.** Integracja przetestowana wyłącznie na symulowanych odpowiedziach API. Nie była
uruchamiana z prawdziwym kluczem, więc jej wpływ na trafność nie jest zmierzony.

Testy automatyczne sprawdzają, że po sprawdzeniu w Google i zapisaniu decyzji ręcznej żadna tabela
nie zawiera danych Google poza `place_id` (także adresu strony z Google), a dane Brave nie są
zapisywane.

## Usuwanie i retencja

- „Usuń” w szczegółach firmy usuwa ją trwale i blokuje ponowne dodanie przy kolejnych skanach.
- Status „Nie kontaktować” ukrywa przycisk WhatsApp i usuwa firmę z widoku „Najlepsze okazje”.

## Kontakt z firmami

- **Polska.** Prawo komunikacji elektronicznej, art. 398 (od 2024-11-10) wymaga **uprzedniej zgody**
  na marketing bezpośredni przez telefon, SMS, komunikatory i e-mail, także wobec firm. Pierwsza
  wiadomość WhatsApp z ofertą do polskiej firmy jest ryzykowna. Aplikacja pokazuje ostrzeżenie przy
  polskich leadach. Rozważ inny pierwszy kontakt (np. osobiście albo telefoniczna prośba o zgodę,
  po konsultacji z prawnikiem).
- Publiczny numer telefonu **nie oznacza zgody** ani aktywnego konta WhatsApp.
- Aplikacja **nigdy nie wysyła** wiadomości. Otwarcie linku wa.me jest zapisywane jako „otwarto
  link”, nie jako wysłanie. Status zmieniasz ręcznie.

## WhatsApp Business Cloud API (przyszłość)

Nie jest częścią MVP. Gdyby był potrzebny dla kontaktów, które **wyraziły zgodę**:

- nowa tabela `consent_records` (firma, kanał, źródło zgody, data, treść zgody, cofnięcie);
- wysyłka tylko szablonami zatwierdzonymi przez Meta i tylko do numerów z ważną zgodą;
- webhook statusów (doręczono/odczytano/odpowiedź) i obsługa „STOP” (rezygnacja → „Nie kontaktować”);
- żadnych nieoficjalnych bibliotek automatyzujących WhatsApp.

## Bezpieczeństwo

- Sprawdzanie stron jest chronione przed SSRF. Dozwolone są tylko http/https na portach 80/443.
  Każdy adres z DNS musi być publiczny (blokada sieci prywatnych, loopback, 169.254.169.254, CGNAT,
  IPv6 ULA). Połączenie idzie do zweryfikowanego IP (ochrona przed DNS rebinding). Każde
  przekierowanie jest sprawdzane osobno. Obowiązują limity czasu, rozmiaru i równoległości.
- Brak logowania: to lokalne narzędzie dla jednej osoby. Docker Compose wystawia aplikację tylko na
  `127.0.0.1`. Nie wystawiaj jej publicznie bez własnej warstwy uwierzytelniania (np. reverse proxy).
- Każda zmiana danych wymaga nagłówka aplikacji (ochrona przed CSRF: inne strony nie mogą wysłać
  żądań do `localhost` w Twoim imieniu).
- W trybie `ENVIRONMENT=production` dokumentacja API (`/api/docs`, `/redoc`) jest wyłączona.
- Nagłówki: Content-Security-Policy (tylko własna domena), `X-Frame-Options: DENY`,
  `Referrer-Policy: no-referrer` (otwarcie strony firmy ani wa.me nie ujawnia adresów z aplikacji),
  `nosniff`, `Permissions-Policy`. Linki zewnętrzne dopuszczają tylko http/https.
- Testy automatyczne sprawdzają każdy endpoint API: zmiana danych bez nagłówka aplikacji zwraca 403.
- Zależności: `pip-audit` i `npm audit --omit=dev` – 0 znanych podatności (2026-10-17).
