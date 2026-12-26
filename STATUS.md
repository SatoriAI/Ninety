# STATUS

Ostatnia aktualizacja: 26.12.2026, 15:50 UTC. Scalone 64 PR-y (#1-#5, #7-#65). Otwarte: tylko #6 (Dependabot, świadomie odłożony). Następna migracja: 0013. Na `Ninety-API` ustawione `PUBLIC_URL` i `BEHIND_PROXY=true`; nic nie jest wdrożone.

## Stan względem bramki

Najbliższa bramka: **M0, 28.12**. Stan: start. Repozytorium jest puste i **publiczne**, więc nic wewnętrznego nie zostało jeszcze wypchnięte.

## Sprawdzenie środowiska (sekcja 1 briefu), 23.12

| Punkt | Wynik |
| --- | --- |
| `api.hevyapp.com` | osiągalne po utworzeniu środowiska `ninety` (401 bez tokenu, czyli sieć działa) |
| `developers.hevy.com`, `docs.expo.dev` | osiągalne |
| `hevyapp.com/labs` | 403 od samej strony (nie od proxy); do odczytu przez wyszukiwarkę albo przez Dawida |
| Adres stagingu | nie istnieje |
| Zmienne środowiskowe projektu | brak (żadnej zmiennej Hevy ani tokenu sesji Ninety) |
| GitHub | uprawnienia admin do `SatoriAI/Ninety`; `gh api` działa; `gh pr`/`gh issue` niedostępne |
| PR i scalanie do `main` | niesprawdzone: repo nie ma jeszcze żadnej gałęzi |
| `CLAUDE.md` i `.claude/agents/` z Ninety | **nie załadowały się** (repo było puste); model i instrukcje podaję w wywołaniach |
| Widoczność repo | **publiczne**; brief wymaga prywatnego |
| Narzędzia | Python 3.13, Node 22, uv, Docker, psql 16, Chromium + Playwright |

Środowisko chmurowe: sesja przeniesiona z `Default` na nowe osobiste `ninety` (dozwolone hosty: `api.hevyapp.com`, `developers.hevy.com`, `hevyapp.com`, `docs.expo.dev`). Kolejne sesje uruchamiać na `ninety`.

## Sekcja 0 briefu

Uzupełniona 23.12 z odpowiedzi Dawida: testu technicznego nie było; Hevy Pro jest, aplikacji OAuth nie ma; hosting Railway, domena później.

## Zadania

| Nr | Zadanie | Strumień | Model | Stan |
| --- | --- | --- | --- | --- |
| - | Audyt Slip → `SLIP-AUDIT.md` | F | Opus | gotowy (148 linii), commit lokalny |
| - | Wymagania review Hevy → `HEVY-RESEARCH-2026-12-23.md`, wnioski w `docs/HEVY-API-NOTES.md` | B | Opus | gotowe |
| - | `docs/RULES-531.md` (szkic, 426 linii, 21 decyzji D1-D21 czeka na Dawida) | A | Opus | gotowy, commit lokalny na `main` |
| 001 | Szkielet repo i bramka `make check` | B/C | Opus | **scalone** 23.12, PR #1, `Review 1/3: APPROVED`, commit 99c3df3. CI na samym #1 nie było (workflow jest w #2); kod przeszedł CI jako część #2 |
| 001b | CI, szablon PR, Dependabot, Commands | B | Opus | **scalone** 23.12, PR #2, `Review 2/3: APPROVED`, CI zielone na 9aee664 (5 zadań) |
| 002 | Poprawki z review szkieletu | C | Opus | **scalone** 23.12, PR #3, `Review 1/3: APPROVED`, CI zielone na be4d815 |
| 003 | Szkielet Expo w przeglądarce + zadanie `app` w CI | D | Opus | **scalone** 23.12, PR #4, `Review 1/3: APPROVED`, CI zielone na d9c024c (po wciągnięciu `main`) |
| 004 | Test Playwright w bramce + sugestie z review #4 | D | Opus | **scalone** 23.12, PR #5, `Review 1/3: APPROVED`, CI zielone na 3f11402 |
| 005 | Jedna usługa do wdrożenia: Dockerfile, serwer podaje zbudowaną aplikację | B/C | Opus | **scalone** 23.12, PR #8, `Review 1/3: APPROVED`, CI zielone (7 zadań) |
| 006 | Robocza strona prywatności `/privacy` | D/G | Opus | **scalone** 23.12, PR #7, `Review 2/3: APPROVED`, CI zielone na 7d3cc05. Zostają 3 pola PLACEHOLDER dla Dawida i sugestia: przełącznik zapisów MCP a `propose_training_max` |
| - | Przeróbka `RULES-531` na postęp per bój (D15) | A | Opus | gotowe, na `main` (467 linii; 20 decyzji nadal czeka na Dawida; 268 sprawdzeń liczb, dwie niezależne implementacje) |
| 007 | Typy silnika i definicja 5/3/1 jako dane | A | **Fable** | **scalone** 23.12, PR #9, `Review 2/3: APPROVED` (critical-reviewer), CI zielone na cf46298. Typy ZAMROŻONE (wpis w `docs/DECISIONS.md`) |
| 008 | Arytmetyka ciężarów, zaokrąglanie, pomocnicze TM | A | Opus | **scalone** 23.12, PR #12, `Review 2/3: APPROVED` (critical-reviewer), CI zielone na 750020d. Recenzent: 144 wartości tabel, 3,68 mln porównań zaokrąglania i 317 tys. konwersji bez rozbieżności |
| 009 | Walidacja stanu, domyślne preferencje, README silnika | A | Opus | **scalone** 23.12, PR #11, `Review 2/3: APPROVED`, CI zielone na 3dd6834. Kodek JSON: zadanie 013 (do zlecenia) |
| 011 | `make migrations-check` na własnej bazie checkoutu | B | Opus | **scalone** 23.12, PR #13, `Review 1/3: APPROVED`, CI zielone na ad494d5 (po wciągnięciu `main` z #10) |
| 013 | Kodek JSON silnika | A | Opus | **scalone** 23.12, PR #14, `Review 2/3: APPROVED`, CI zielone na e2c4a76 |
| 014 | Pierwsza pełna wersja `server/openapi.yaml` (30 operacji) + kontrola kontraktu na czas budowy | C | **Fable** | **scalone** 23.12, PR #15, `Review 3/3: APPROVED` (trzy rundy, limit wykorzystany, bez otwartych uwag), CI zielone na 52da578. Kontrakt ZAMROŻONY (wpis w `docs/DECISIONS.md`). CTO przeczytał `docs/API.md` w całości i zarys kontraktu (operacje, zabezpieczenia, schematy), nie każdą linię 2342-liniowego YAML-a |
| 015 | `plan` i `initial_state` w silniku | A | Opus | **scalone** 24.12, PR #16, `Review 2/3: APPROVED` (critical-reviewer), CI zielone na 4feb9db. Do następnego zadania silnika: test notatki tygodnia 3 (znacznik `1+`), jedna funkcja `refuse` |
| 018 | `advance`, `skip`, `count_anyway` w silniku | A | Opus | **scalone** 24.12, PR #20, `Review 2/3: APPROVED` (critical-reviewer), CI zielone na b9e2b81. Dla serwera: ręczne zaliczenie przeterminowanego treningu to `ValueError` (zmapować na odmowę); skip dostarczony dwa razy przesuwa dwa razy (serwer stosuje jeden raz) |
| 019 | `list_programs`, `preview_program` (podgląd bez logowania) | C | Opus | **scalone** 24.12, PR #21, `Review 2/3: APPROVED` (reviewer), CI zielone na 4145084 (z wciągniętym `main`). Do reguł: linia dla przykładowych TM przed `propose_program`; przykładowe TM do potwierdzenia przez Dawida |
| 020 | Logowanie w aplikacji: ekran, strona powrotu, sesja, wylogowanie | D | Opus | **scalone** 24.12, PR #23, `Review 2/3: APPROVED` (critical-reviewer), CI zielone na f86a4ed. `make test-app` wymaga teraz Postgresa (wiersz w `CLAUDE.md` poprawiony). Do zadania serwera: CSP i nagłówki stron aplikacji, limit długości `code`. Porządki aplikacji: po nieudanym „Sign out everywhere” odczytać sesję ponownie; powód przy odmowie ponownego połączenia; testy dwóch strażników proxy |
| 021 | Uwierzytelniony klient Hevy (odczyty) i odświeżanie tokenów | B | Opus | **scalone** 24.12: (a) PR #22, (b) PR #26 (`Review 2/3: APPROVED`, critical-reviewer, CI zielone na fc6abba). Sugestie z rundy 2 w zadaniu 024 |
| 024 | Poprawki po review klienta odczytów | B | Opus | **scalone** 24.12, PR #27, `Review 2/3: APPROVED` (critical-reviewer), CI zielone na 8ca6255. Dla zadania mapującego trening na silnik: `NotUsable` = brak wartości, nigdy 0; typ zestawu nie do użycia nie jest liczony. Pierwszy prawdziwy odczyt: czy każdy zestaw i ćwiczenie ma niepowtarzalny `index` |
| 025 | Podgląd programu bez logowania w aplikacji | D | Opus | **scalone** 24.12, PR #29, `Review 2/3: APPROVED` (reviewer), CI zielone na 983cb23. Porządki aplikacji (kolejność): na telefonie po kliknięciu przykładowych liczb przewinąć plan na górę ekranu; przycisk próbek wyżej; porównywanie tygodni bez ponownego klikania; wybór pracy uzupełniającej i sprzętu; przeniesienie wpisanych liczb do konfiguracji po zalogowaniu. Niesprawdzone: czytnik ekranu, Safari, Firefox, fizyczny telefon |
| 026 | Zapis do Hevy: klient zapisu, własność, jednorazowa kopia (migracja 0005); `accept_proposal`, dziennik zmian; `undo_last_change` | B/C | Opus | (a) **scalone** 24.12, PR #30. (b1) `accept_proposal`, dokańczanie przez ponowne przyjęcie, `list_changes`, `read_change`, `Session.program`, migracja 0007: PR #35 (źródło +1277, testy +1032), CI zielone na 2934533; `Review 1/3` u critical-reviewer (Fable) w toku. (b2) worker ponawiający `pending` (24 h) - po (b1). (c) `undo_last_change` po (b). **Uwaga wdrożeniowa:** po wdrożeniu #35 przyjęcie propozycji zapisuje do prawdziwego konta Hevy - najpierw lista do potwierdzenia w `docs/HEVY-API-NOTES.md` i strona prywatności. Kontrakt nie ma miejsca na: ostrzeżenie przed przyjęciem, że aktualizacja zastępuje całą rutynę; zdanie dla trwałych błędów |
| 027 | Dopuszczanie żądań: seria żądań nie może zatrzymać serwera | C | Opus | **scalone** 24.12, PR #31, `Review 2/3: APPROVED` (critical-reviewer), CI zielone na 742cd8c. Później: timeout blokady wiersza konta; udział konta w pasie Hevy; więcej niż jeden proces; test wielkości pasa Hevy (`HEVY_CALLS`); aplikacja montowana przez `app.mount` nie jest objęta testem drzewa; MCP musi wołać `Admission.admit` samo |
| 028 | Porządki aplikacji po review #23 i #29 | D | Opus | **scalone** 24.12, PR #32, `Review 2/3: APPROVED` (critical-reviewer), CI zielone na 831793e. Do przeglądu tekstów i drobiazgów: „Start again.” na stronie głównej; cyfry starej jednostki pod nową etykietą, gdy żądanie próbek zawiedzie; plan poza ekranem po zmianie tygodnia na telefonie |
| 029 | Po treningu: rekord treningu, mapowanie na silnik, ocena i propozycja (migracja 0006); sześć operacji | B/C | Opus | **scalone** 24.12: (a) PR #33, (b) PR #37 i PR #38 (`Review 2/3: APPROVED`, critical-reviewer; CI zielone na b825b0f). Nie zrobione: tryb automatyczny (osobne zadanie). Staging: kolejność listy treningów Hevy |
| 030 | Zmiana kontraktu (opisy i jedna nullowalność) | C | Opus | **scalone** 24.12, PR #34, `Review 3/3: APPROVED` (reviewer, trzy rundy), CI zielone na dc8afb4. Do następnej zmiany kontraktu: ostrzeżenie w `Effect`; `hevy_refused` miesza przyczyny; kody dla 413/400 i `rate_limited` na operacjach; limity talerzy i treści; sortowanie list treningów; pusty skutek przy identycznym programie |
| 031 | Aplikacja: konfiguracja programu, ekran propozycji, odrzucenie, lista propozycji (bez przyjęcia) | D | Opus | **scalone** 24.12, PR #36, `Review 2/3: APPROVED` (reviewer), CI zielone na 04f983d. Zostaje: fokus po przygotowaniu/odrzuceniu; powrót do formularza w trakcie oczekiwania nic nie mówi (propozycja jest na stronie głównej); nowe zrzuty; strona prywatności o liczbach w karcie. Lista „co musi wiedzieć ekran przyjęcia” w komentarzu rundy 2 na PR #36 |
| 032 | Ocena treningów czekających w kolejce przed zmianą ręczną / zmianą jednostki (funkcja dla jednego konta, 503 gdy nie da się odczytać) | B | Opus | **scalone** 25.12, PR #41, `Review 1/3: APPROVED` (critical-reviewer), CI zielone na 01ea18b. Zostaje (wąski przypadek, nowe zadanie tylko jeśli zdecydujemy): własna zmiana użytkownika zaproponowana w sekundach przed rundą workera nadal robi z treningu `stale` - zamknięcie wymaga oceny przed zajęciem boju przez propozycję użytkownika (zmiana proponowania i kontraktu). Drobne: trening, na którym nasz kod się wywraca, blokuje przyjęcia do czasu, aż worker go porzuci; limit 10 bez testu; dokumentacja 503 (wcześniejsze treningi są już ocenione) |
| 033 | Worker ponowień zapisów (026 b2): 24 h, pierwszy odczyt rutyny, migracja 0008 | B | Opus | **scalone** 24.12, PR #39, `Review 1/3: APPROVED` (critical-reviewer), CI zielone na 0ece374. **Wdrożenie: trzecia usługa `python -m server.worker.finish_changes`.** Downgrade 0008 gubi pierwsze odczyty. Do zmiany kontraktu: słowa dla rutyny przejętej i dla odmowy własnej bramki (dziś `hevy_unavailable`) |
| 034 | Aplikacja: przyjęcie propozycji, ekran zmiany, stan rutyn na stronie głównej, lista zmian (bez cofnięcia) | D | Opus | **scalone** 25.12, PR #40. Trzy rundy `CHANGES REQUESTED`, potem `Verification after Review 3/3: PASSED` jednej poprawki; **decyzja CTO o scaleniu po weryfikacji** (odstępstwo od „scalam po APPROVED”: limit rund wyczerpany, jedyna otwarta uwaga naprawiona i sprawdzona przez tego samego recenzenta, CI zielone na 269e7f6, kod `TwoSteps` przeczytany). Zostaje: „Sign out” (jeden krok) tuż nad „Sign out everywhere” może złapać drugie naciśnięcie, gdy strona się przesunie (kończy tylko sesję tej karty); wersje natywne liczą oczekiwanie od pokazania kroku - osobne sprawdzenie; telefon fizyczny - testy ręczne Dawida |
| 035 | `undo_last_change` (026 c): program wstecz, zapis `held_before`, szerszy kształt rutyny, migracje 0009 i 0010 | B | Opus | **scalone** 25.12: PR #42 i PR #43 (`Review 1/3: APPROVED`, critical-reviewer; CI zielone na 6e0506d). Ograniczenia (do dokumentacji/kontraktu): wiersz (a) może nadpisać edycję użytkownika bez przywrócenia (jest w `held_before` cofanej zmiany, cofnięcie mówi `differed` false) - wymaga niepotwierdzonej zmiany pod spodem; wiersz (a) opiera się na równości dwóch planów jako JSON (po wydaniu zmieniającym wyjście planu każde cofnięcie starszej zmiany pisałoby plan); po cofnięciu ręcznego zaliczenia nie da się zaliczyć ponownie; `dry_run` ≠ `recalculate` dla cofniętego treningu; downgrade 0010 gubi zapisy cofnięć. Trzy mutacje nietrzymane |
| 036 | Tryb automatyczny: serwer sam przyjmuje propozycję z treningu (worker, `recalculate`, `simulate_workout`) | B | Opus | **scalone** 25.12, PR #44, `Review 2/3: APPROVED` (critical-reviewer), CI zielone na ed75d93. Do zmiany kontraktu: trening odrzucony/cofnięty nie jest przyjmowany automatycznie przy `recalculate` |
| 037 | `delete_account` (ostatnia operacja kontraktu) i resztki po cofnięciu | B | Opus | **scalone** 25.12, PR #45, `Review 2/3: APPROVED` (critical-reviewer), CI zielone na 1ec3ef9. **Serwer obsługuje cały kontrakt** (`not_implemented_yet.txt` pusty). README: zdanie o usuwaniu kont po 30 dniach dopisze zadanie 041 (jawnie przydzielone) |
| 038 | Druga zmiana kontraktu: `first_change`, `demo`, `replaces`, nazwa boju w werdykcie, ID czekającej propozycji w 409, dwa powody niepowodzenia, `recalculate` w trybie automatycznym, ponowne ręczne zaliczenie po cofnięciu, teksty | C/B | Opus | **scalone** 25.12, PR #46, `Review 2/3: APPROVED` (critical-reviewer), CI zielone na c0aa07c; migracja 0011 (**wdrożenie: migracja przed nowym kodem**). `replaces` i `Verdict.name` nie są w `required` (fixtury aplikacji przestałyby się kompilować) - następne zadanie aplikacji czyni je wymaganymi. Luka: rutyna, której każda próba kończy się odmową własnej bramki, nadal kończy jako `hevy_unavailable`. Autor dopisał zdanie do reguł 8.7 (ponowne ręczne zaliczenie po cofnięciu) - do oceny w review i do zatwierdzenia przez Dawida. Konflikt z #45 w `judging.py`: drugi scalany PR wciąga `main` |
| 039 | Aplikacja: cofnięcie zmiany, nowe pola kontraktu zamiast wnioskowania | D | Opus | **scalone** 25.12, PR #48, `Review 2/3: APPROVED` (reviewer), CI zielone na d289b11. Zostaje do następnego zadania aplikacji: sformułowanie po utraconej odpowiedzi „Try again”; test nazwy karty rutyny z `before` bez zastąpienia; „Sign out”: trzecie z trzech naciśnięć co 300-400 ms przechodzi (przyjęte) |
| 040 | Porządki: limity czasu CI (`server`, `app` → 20 min), usługi w `README.md`, `make worker` | A | Opus | **scalone** 25.12, PR #47, `Review 1/3: APPROVED` (reviewer), CI zielone na 95807c9. Tabela komend w `CLAUDE.md` poprawiona przez CTO (commit na `main`). Po scaleniu #45: dopisać do wiersza sprzątania w README usuwanie kont po 30 dniach |
| 041 | Nagłówki odpowiedzi: CSP dla stron aplikacji, `nosniff`, HSTS poza trybem lokalnym, brak CORS | B | Opus | **scalone** 25.12, PR #49, `Review 1/3: APPROVED` (reviewer) + zmiana po zatwierdzeniu zlecona i przeczytana przez CTO (usunięty COOP, 10 linii), CI zielone na 4635d2c. Testy ręczne: logowanie i wygląd w Firefoksie i Safari; HSTS pamiętane rok. Otwarte: limit treści dla `start_sign_in` i `create_session` |
| 042 | Pierwszy zapis do Hevy zawsze przez użytkownika: strażnik dla asystenta w `accept` i `undo`, tekst kontraktu | B/C | Opus | **scalone** 25.12, PR #50, `Review 2/3: APPROVED` (critical-reviewer), CI zielone na bb6100e. Przyjęte ograniczenie (opisane w `docs/ARCHITECTURE.md` przez CTO): gdy pierwsza zmiana użytkownika zrobiła kopię, a Hevy nie odpowiedziało, żądanie asystenta może utworzyć folder i zapisać swój plan do jednej rutyny przed planem użytkownika |
| 043 | MCP, PR 1 i 2 projektu: kontrakt czterech operacji dla asystentów; tabele żądań i grantów, sesja `assistant` związana z `/mcp`, migracja 0012 | B/C | **Fable** (autoryzacja MCP) | część A **scalona** 25.12, PR #51, `Review 2/3: APPROVED` (critical-reviewer), CI zielone na c232eb6. Część B zbudowana lokalnie (ok. 750 linii), dzielona na B1 (tabele i domena, migracja 0012) i B2 (cztery trasy); `store_request` jedyną bramą dla danych klienta. Do endpointów OAuth: żądanie z `ninety:propose` bez `ninety:read` - zdecydować, co z nim robić |
| 044 | Aplikacja: ustawienia (tryb automatyczny, zapisy asystenta, pauza), usunięcie konta, strona prywatności z kodu | D | Opus | **scalone** 25.12, PR #53, `Review 2/3: APPROVED` (reviewer), CI zielone na f771e85 (`app` 13 min 26 s z 20 - pilnować). Strona prywatności nadal szkic: operator, kontakt, region, kopie zapasowe, czas trzymania logów hosta - **Dawid** |
| 045 | Serwer, trzy drobiazgi: zdanie 503, limit treści przy logowaniu, `replaces` i `Verdict.name` wymagane | C | Opus | **scalone** 25.12, PR #52, `Review 1/3: APPROVED` (reviewer), CI zielone na 225850e. Dwa zdania 503 pod jednym kodem. Zdanie pierwsze trzyma tylko test przeglądarkowy aplikacji |
| 046 | MCP, PR 3 projektu: endpointy OAuth (metadane serwera autoryzacji, `/oauth/authorize`, `/oauth/token`, dokument klienta, `MCP_CLIENT_HOSTS`) | B | **Fable** (autoryzacja MCP) | **scalone** 25.12, PR #56, `Review 2/3: APPROVED` (critical-reviewer; RFC czytane z lustra), CI zielone na a34ca1e. Listy do `/mcp` i do pierwszego połączenia Claude/ChatGPT: komentarze PR #56 |
| 047 | Aplikacja: lista treningów, jeden trening, „recalculate now”, policz ręcznie, symulacja w demo | D | Opus | **scalone** 26.12, PR #58, trzy rundy (3/3 z dwoma zdaniami do poprawy, poprawione i przeczytane przeze mnie), CI zielone na d20c3d2 |
| 048 | Serwer: `no-store` także na błędach (wszystkie routery z danymi konta), `approve` tylko boolean, testy czterech mutantów, test tabeli retencji aplikacji względem stałych serwera | C | Opus | **scalone** 25.12, PR #57, `Review 1/3: APPROVED` (reviewer; 438 żądań porównanych z `main`, 242 zyskały nagłówek, nic innego się nie zmieniło), CI zielone na ba3cc44. Wpis w `docs/DECISIONS.md` dopisałem sam |
| 049 | MCP, PR 4 projektu w dwóch częściach: A endpoint `/mcp` (transport, weryfikacja tokenu, metadane zasobu, admisja, zakresy) z dwoma narzędziami; B pozostałe narzędzia, w tym pięć z zakresu | B | Opus (zaczęte na Fable, przekazane 25.12) | **scalone** 26.12: A PR #59, B PR #60, oba `Review 1/3: APPROVED` (critical-reviewer, Opus) |
| 050 | MCP, PR 5 projektu, aplikacja: ekran zgody `/connect` i lista podłączonych asystentów | D | Opus | **scalone** 26.12, PR #61, `Review 2/3: APPROVED` (critical-reviewer, Opus), CI zielone na bc7dea1; przeczytałem kod decyzji |
| 051 | Aplikacja: „Look for new workouts” i drobiazgi z review | D | Opus | część 1 **scalona** 26.12, PR #64, `Review 2/3: APPROVED` (reviewer), CI zielone na 8b5513d, kod przeczytany. Część 2: strony z „wstecz”, PR #65, **scalona** 26.12 (1c82356), krytyczne `Review 2/3: APPROVED`, CI zielone na aca64b4, różnica od zatwierdzonej wersji przeczytana. Na etap wyglądu: linia tekstu w pustym miejscu drugiego kroku; bez miejsca przy odrzuconym/cofniętym treningu; testy z sugestii rundy 2 |
| 052 | Serwer, po review PR #60: limit nieaktualnych propozycji asystenta (20), udział `/mcp` w miejscach konta (2 z 5), opisy narzędzi o demo | B | Opus | **scalone** 26.12, PR #62, `Review 1/3: APPROVED` (critical-reviewer), CI zielone na ce3c127; różnicę po review przeczytałem |
| 053 | CI: podział zadania `app` na równoległe części (16 z 20 min) | - | Opus | **scalone** 26.12, PR #63, `Review 1/3: APPROVED` (reviewer). 13-16 min → 6,5 min (11 przy wolnym mirrorze). `server` 10-11 min z 20: dzielić, gdy przekroczy 14 |
| 022 | `set_training_max`, `change_unit` w silniku | A | Opus | **scalone** 24.12, PR #24, `Review 1/3: APPROVED` (critical-reviewer), CI zielone na 5048427. Silnik kompletny dla 5/3/1. Dla serwera (`accept_proposal`): przesunąć `opened_at` przy zapisie; ocenić oczekujące treningi przed zastosowaniem zmiany; test na oba. Do decyzji Dawida: ostrzeżenie przy zmianie jednostki (tam i z powrotem zawsze zabiera 0,5 kg albo 1-2 lb). Porządki: README silnika (round trip nigdy nie jest tożsamością), linia >80 pod D11 (b), jedna funkcja na powtórzone kontrole |
| 023 | Stan programu, ustawienia i propozycje w bazie (migracja 0004), dziesięć operacji bez zapisu do Hevy | C | Opus | **scalone** 24.12: (a) PR #25, (b) PR #28 (`Review 2/3: APPROVED`, reviewer, CI zielone na 7e79c70). Seria żądań: zadanie 027, warunek wdrożenia |
| 016 | Tekst strony prywatności wg kontraktu + własny port testów przeglądarkowych | D/G | Opus | **scalone** 23.12, PR #17, `Review 2/3: APPROVED`, CI zielone na 28d97a6. Do sprawdzenia przez Dawida w aplikacji Hevy: ekran połączonych aplikacji. Sugestie na później: "can never change your settings" a preferencje przez propozycję; czas życia tokenu asystenta |
| 017a | Konta, tokeny Hevy szyfrowane (AES-256-GCM), klient OAuth Hevy (prawdziwy + zastępczy), migracja 0003 | B/C | Opus | **scalone** 24.12, PR #18, `Review 2/3: APPROVED` (critical-reviewer), CI zielone na 59202f3 |
| 017b | Sześć operacji sesji, zależność uwierzytelniająca, limit zapytań, webhook bez konta, przejście lokalne | C | Opus | **scalone** 24.12, PR #19, `Review 3/3: APPROVED` (critical-reviewer, trzy rundy), CI zielone na 5e6cab4. Do zadania porządkowego: odrzucić `%00` w użytkowniku i haśle `DATABASE_URL`; powtórzony klucz parametru; uwierzytelnianie bez trzymania transakcji przez całą trasę; bogatsze `AccountRows` |
| 010 | Odbiornik webhooka, migracja 0002 | C | Opus | **scalone** 23.12, PR #10, `Review 2/3: APPROVED` (critical-reviewer), CI zielone na 7e659f4 |

`docs/CONVENTIONS.md` i `docs/DECISIONS.md` napisane przez CTO, commit lokalny na `main`.

Decyzja Dawida 23.12: pracujemy na repo publicznym. `main`, `internal` i gałęzie zadań wypchnięte. Uwaga: gałąź `internal` (brief, audyt Slip, badanie Hevy) jest przez to publicznie widoczna.

## Blokady

1. Decyzja D15 w `RULES-531` (licznik per bój czy cały tydzień) wstrzymuje projekt typów silnika i kontraktu.
2. Brak aplikacji OAuth i projektu Railway: staging nie może powstać.

## Ustalenia z badania Hevy (23.12), ważne dla planu

- Review: formularz w portalu (opis do 500 znaków, link do demo, e-mail, oświadczenie „nie klon”), „5-7 dni”. **Odrzucenie = nikt nie może się połączyć z aplikacją.** Zgłoszenie do Labs nie wymaga review.
- Kategorie Labs z drugiej ręki: AI & Agents, Insight, Utility, Data Visualization, Staff Favorite, Community Choice. „Niche solution” z briefu niepotwierdzone. Strona zasad (hevyapp.com/labs/rules) nieczytelna z maszyny (403).
- Zakresy OAuth ustawia się przy tworzeniu aplikacji i chyba nie da się ich zmienić. Rekomendacja: `read-workout`, `modify-routine`, `read-exercise`.
- Regulamin s.6(b) zakazuje „proxy ogólnego przeznaczenia”; nasze MCP zwraca tylko dane programu Ninety. Do rozważenia pytanie do Hevy.
- Po nieudanych ponowieniach Hevy USUWA adres webhooka z aplikacji.

## Konta OAuth (limit 10)

Brak.

## Licznik Fable

Zadania zlecone: 72 (z review), Fable 20. Na Fable: 19 (projekt typów, review typów, review webhooka, review arytmetyki, projekt kontraktu, review `plan`, review 017a, review 017b, review `advance`, review odświeżania tokenów, review logowania w aplikacji, review zmiany TM i jednostki, review klienta odczytów, review poprawek klienta, review klienta zapisu, review dopuszczania żądań, review porządków aplikacji, review treningów, review przyjęcia propozycji). To 29%: zgłoszone Dawidowi 23.12.

## Odpowiedzi Dawida 23.12 (wieczór)

- D15: zapytał „może per bój i cały tydzień do wyboru?”. Przyjęte roboczo: per bój jako jedyny tryb teraz, tryb tygodniowy jako możliwy wybór po skończeniu pierwszego. Do potwierdzenia.
- Railway: usługi `Ninety-*` w ISTNIEJĄCYM wspólnym projekcie „Mark 0” (workspace Deployment Hub, środowisko `production`, tam też Slip i inne aplikacje Dawida, wspólny Postgres i Redis). Nie zakładamy osobnego projektu ani środowiska stagingowego. „Staging” w briefie = to jedno wdrożenie. Jedna domena, domyślna od Railway.
- Zasady Labs: strona `www.hevyapp.com/labs/` przeczytana (host dodany do środowiska). Kategorie potwierdzone, w tym **Niche solution** (1000 EUR) i Utility (1000 + 500). Jedna kategoria na zgłoszenie. Community choice = najwięcej połączonych kont Hevy (1500 EUR), Staff favorite 2500 EUR. Zgłoszenie: formularz na developers.hevy.com/labs, link lub instalacja, repo, trzy zrzuty. 16.12 otwarcie, 16.01 koniec, 20.01 wyniki. Podstrona `/labs/rules/` stoi za weryfikacją antybotową, nieprzeczytana.
- Review: Dawid pyta, czy to review od komisji. Wyjaśnione: nie, to osobny przegląd aplikacji OAuth przez Hevy (limit 10 kont). Decyzja nadal otwarta.

UWAGA przy pracy w Mark 0: to produkcja innych aplikacji. Nie ruszać cudzych usług ani wspólnych zmiennych. Slip stosuje `.railway/railway.ts` jako nazwaną część `slip`; nie dotyka zasobów, których nie zadeklarował.

## Odpowiedzi tymczasowe na 8 pytań z kontraktu (CTO, 23.12; Dawid NIE potwierdził)

Kontrakt jest scalony z tymi odpowiedziami. Zmiana po potwierdzeniu = PR zmiany kontraktu.
1 demo to tryb konta z zapisem do Hevy; 2 własne akcje zawsze najpierw jako propozycja; 3 pauza = żaden trening nie jest oceniany; 4 jedna operacja usunięcia (rozłącza i usuwa); 5 zapisy MCP i tryb automatyczny domyślnie wyłączone; 6 utrata dostępu do Hevy = usunięcie po 30 dniach; 7 zostaje `started_at`, bez `received_at`; 8 bez nazwy użytkownika i zdjęcia.
Do tego: pierwszej zmiany (utworzenie folderu i rutyn) nie da się cofnąć, co jest napięciem z zasadą 2 w `CLAUDE.md`; dopisanie wyjątku do zasady wymaga zgody Dawida.

Do rozstrzygnięcia w regułach przed implementacją cofania: czy zapis cofnięcia przesuwa `opened_at` (sekcja 8.6) i wyjątek dla ponownego przeliczenia cofniętego treningu.

## Decyzja 24.12: kiedy zmiana otwiera bój na nowo

Serwer przesuwa `opened_at` dwa razy dla każdego boju, którego rutynę zmiana planuje na nowo: w chwili przyjęcia i ponownie w chwili zapisu rutyny do Hevy. Bój, którego rutyny zmiana nie planuje, zachowuje `opened_at`. Skutek: trening czekający na przyjętą propozycję jest potem `stale` na bojach planowanych na nowo, a oceniany od nowa na bojach tylko wstrzymanych. Zapisane w `RULES-531` 8.7 i `docs/API.md`. **PR #35 musi przesuwać `opened_at` także przy przyjęciu** (dziś tylko przy zapisie) - do przekazania autorowi po review rundy 1.

## Warunki pierwszego wdrożenia

Zadanie 027 (dopuszczanie żądań) scalone 24.12 (spełnione); baza `ninety` utworzona przez Dawida; sekrety ustawione; hasło Postgresa w dozwolonych znakach; strona prywatności mówi o jednorazowej kopii rutyn (ID na czas życia konta, pełna treść 30 dni); codzienne sprzątanie zaplanowane na Railway.

## Do potwierdzenia na wdrożeniu przed pierwszym zapisem do Hevy (z zadania 026)

Czy nowa rutyna jest od razu widoczna na liście; czy tytuły mogą się powtarzać; co odpowiada utworzenie rutyny z nieistniejącym `folder_id`; czy `weight_kg` zachowuje 3 miejsca; tytuły czterech ćwiczeń w API (`Overhead Press (Barbell)`, `Deadlift (Barbell)`, `Bench Press (Barbell)`, `Squat (Barbell)`) na koncie Dawida; limity: 40 utworzeń i 20 aktualizacji rutyn na 5 minut.

## Lista kontrolna pierwszego wdrożenia i pierwszego prawdziwego logowania (z review #19)

Railway: `X-Real-IP` jest ustawiany i nadpisywany, gdy klient przyśle własny; `BEHIND_PROXY=true`; `FORWARDED_ALLOW_IPS` nieustawione; jeden proces; logi bez parametrów adresu wywołania zwrotnego; `ENVIRONMENT` nigdy `local`; `TOKEN_ENCRYPTION_KEY` to 32 losowe bajty i ma kopię u Dawida.
Hevy: status i treść odpowiedzi na zużyty token odświeżania i na błędny client secret; czy odpowiedź odświeżenia ma `expires_in`; czy ponowne wysłanie zużytego tokenu kończy nowsze; czy `state` wraca przy `error=access_denied`; status i treść odrzuconej wymiany; dokładna zgodność redirect URI; czy Hevy ogranicza wymiany, które może wywołać atakujący (20/min na adres); podpis webhooka na prawdziwej dostawie.
Po ekranie logowania w aplikacji: zachowanie historii przeglądarki dla adresu powrotu z kodem.

## Forma `DATABASE_URL` na wdrożeniu (z review #19)

Schemat `postgresql://` (nie `postgres://`); parametry tylko `sslmode`, `channel_binding`, `connect_timeout`. Hasło: litery, cyfry i ``! " $ & ' ( ) * + , - . : ; < = > [ \ ] ^ _ ` { | } ~`` bez zmian; `#`, `/`, `?`, `@`, spacja i znaki spoza widocznego ASCII zakodowane procentowo; dosłowny `%` jako `%25`. Inaczej usługa nie wystartuje (komunikat podaje tylko nazwę ustawienia). Dawid sprawdza hasło wspólnego Postgresa sam.

## Do zadań serwera (z review #18)

- Odświeżanie tokenów: zablokować wiersz połączenia i sprawdzić ponownie to, co odczytano, bo `attach_tokens` może podmienić tokeny w trakcie odświeżania.
- Zadanie usuwania konta woła `remove_account`; logowanie z wymianą kodu w toku nie ma jeszcze identyfikatora użytkownika, więc usunięcie go nie znajdzie (tokeny znikają po 2 minutach albo przy sprzątaniu).
- `key_id` nie jest uwierzytelniony: żaden z dwóch błędów otwierania szyfrogramu nie może sam wyzwalać niczego niszczącego.
- Limit czasu wymiany nie obejmuje rozwiązywania nazw i nawiązywania połączenia (do ok. 10 s na adres ponad 20 s).

## Do zadań serwera (z review #14, #15, #17)

- Usunięcie konta nie odwołuje zgody po stronie Hevy (brak udokumentowanego endpointu): Hevy może dalej wysyłać webhooki dla usuniętego użytkownika. Odbiornik nie może ich nagrywać (nieznany `userId` = odpowiedź 200 bez zapisu).
- Kodek przyjmuje znak NUL w tekście, a `jsonb` go odrzuci: sprawdzić przy pierwszym zapisie stanu.
- Pierwszy zapis do Hevy, na który nie przyszła odpowiedź (timeout): zmiana stoi z rutyną `pending`.

## Zadania naprawcze i ustalenia z review #10 i #13

- Log samego Postgresa nadal zawiera wartości wierszy przy błędach (`DETAIL: Failing row contains ...`). Na Railway to wspólny Postgres Dawida: `log_error_verbosity = terse` to ustawienie całego serwera, decyzja Dawida. Załatwić przed pierwszą tabelą z tokenami.
- Dwie ścieżki poza przepisywaniem błędów: konwersja odczytanej wartości kolumny `Enum` i silnik Alembica. Nie dodawać kolumny `Enum` ani migracji danych bez domknięcia tego.
- Usunięcie `close_resets_only=False` zawiesza testy zamiast je wywrócić; komunikat NOT NULL nie podaje kolumny.
- `test_migrations_check` nie wykrywa modelu z migracją, który nie jest zaimportowany w `server/migrations/env.py` (sprawdzenie biegnie w pytest, gdzie modele są już załadowane). Dopisać test albo uruchamiać `alembic check` w osobnym procesie.
- Testy przeglądarkowe: stały port 8812, równoległe biegi dwóch checkoutów testują ten sam build. Własny port na checkout albo błąd przy zajętym porcie.
- Lista dozwolonych nagłówków w nagraniu webhooka: przy pierwszej prawdziwej dostawie Hevy nie zobaczymy innych nagłówków (pytanie otwarte 7).
- Czyszczenie nagrań (`python -m server.worker.clean_up`) nie jest nigdzie uruchamiane: ustawić dzienne zadanie na Railway po wdrożeniu. Pula połączeń i `connect_timeout` do ustawienia przy wdrożeniu.

## Do dopisania w RULES-531 (po review PR #12, jednym commitem)

- Siedem rozstrzygnięć z zadania 008 (linia bez zaokrąglenia, TM równe 0 odmawiane, 0 powtórzeń odmawiane, trzy tryby zaokrąglania, talerze z limitem par, siatka TM przy zmianie jednostki, "x 1 reps") w brzmieniu zaakceptowanym przez recenzenta.
- D18 (b): tydzień nieudany przez za niski ciężar zapisywany jako `complete_missed` bez cytowanych zestawów.
- Co robi obniżenie TM, gdy wynik schodzi do zera (zgłoszone w 009).
- `first_stage_tm` a TM w pierwszym etapie (niezdefiniowane).

## Railway (stan 23.12)

Usługa `Ninety-API` utworzona w Mark 0 / production (id 2a82a7d4-bab1-43c0-bcb8-d74c6eb31960), BEZ podłączonego źródła. Ustawione: `ENVIRONMENT=production`, `DATABASE_URL` jako referencja do zmiennych usługi Postgres z bazą `ninety`, Dockerfile `./Dockerfile`, komenda przed wdrożeniem `alembic -c server/alembic.ini upgrade head`, health check `/health`, restart ON_FAILURE x5, region europe-west4, prywatna nazwa `ninety-api`. Domeny jeszcze nie ma.
Domena wygenerowana 23.12: `ninety-api-production-d299a995.up.railway.app` (usługa nadal bez źródła, nic nie wdrożone).
Dla aplikacji OAuth w portalu Hevy: redirect URI `https://ninety-api-production-d299a995.up.railway.app/api/v1/auth/hevy/callback`, webhook `https://ninety-api-production-d299a995.up.railway.app/webhooks/hevy`, zakresy `read-workout`, `modify-routine`, `read-exercise`.
Przed pierwszym wdrożeniem po scaleniu 017b na usłudze muszą istnieć: `ENVIRONMENT` (jest), `DATABASE_URL` (jest), `PUBLIC_URL=https://ninety-api-production-d299a995.up.railway.app` (bez ścieżki; mogę ustawić sam, to nie sekret), `BEHIND_PROXY=true` (mogę ustawić sam), `HEVY_CLIENT_ID`, `HEVY_CLIENT_SECRET`, `TOKEN_ENCRYPTION_KEY` (`openssl rand -base64 32`) - te trzy ustawia Dawid, nie trafiają na czat. Bez nich usługa nie wystartuje. Zadanie czyszczące potrzebuje tych samych zmiennych. Do sprawdzenia na wdrożeniu: czy Railway nadpisuje `X-Real-IP` przysłany przez klienta; czy Hevy odsyła `state` przy odmowie zgody.
Czeka na: `CREATE DATABASE ninety;` od Dawida. Potem: podłączyć repo `SatoriAI/Ninety` (gałąź `main`), wygenerować domenę, sprawdzić `/health` i `/privacy`, podać Dawidowi redirect URI i adres webhooka.
Do strony prywatności: region bazy to europe-west4 (Holandia); wolumen Postgresa ma kopie DAILY i WEEKLY (okres przechowywania kopii do ustalenia).

## Następne trzy kroki

1. Review i scalenie 008, 009, 010. Potem: `plan()` (011), `advance()` (012), brief na `server/openapi.yaml` (Fable). Migracje: 0002 przydzielona zadaniu 010.
2. Po utworzeniu bazy przez Dawida: pierwsze wdrożenie `Ninety-API`, domena, test ręczny `/health`.
3. Zadanie 008: odbiornik webhooka zapisujący surowe żądania (migracja 0002, usuwanie po 14 dniach).

### 24.12, PR #35 runda 1 (critical-reviewer): CHANGES REQUESTED

Blokujące: (1) przy ponowieniu `replaced` nie zawsze jest tym, co Hevy trzymało tuż przed zapisem (rozpoznanie „już zapisane” po samych notatkach; przełącznik rozgrzewki nie zmienia notatek); (2) brak testu filtra konta w `follow`; (3) migracja 0007 nie wchodzi ponownie po własnym downgrade, gdy coś przyjęto; klucze obce `changes.proposal_id` i `changes.undoes` bez konta.
Decyzje CTO przekazane autorowi jako wiążące: `opened_at` przesuwa się przy przyjęciu i przy zapisie dla bojów z `result.plans`; pozostałe propozycje innych bojów są przeliczane z nową wersją (ani `mark_stale`, ani worker ich nie kończy); czekające treningi oceniane przed zmianą ręczną i zmianą jednostki przez kod z zadania 029; `mcp_writes` sprawdzane pod blokadą na początku każdego żądania asystenta, a zmiana przyjęta przy włączonym przełączniku jest dokańczana przez to żądanie; migracja 0007 po 0006.
Do workera ponowień i cofnięcia: 24 h liczone od `pending_since`; starsza zmiana, której rutynę przejęła nowsza, zostaje `pending` na zawsze, jeśli worker jej nie zakończy; blokada martwego procesu 15 min, utracone utworzenie 10 min; `changes.undoes` z kontem; cofnięcie przywraca tytuł, ćwiczenia, zestawy i przypięte notatki (szerszy kształt w `server/hevy/contents.py`).
Staging przed pierwszym prawdziwym przyjęciem: czy Hevy kopiuje wartości ukończonego treningu do rutyny i nie rusza `pinned_notes`; czy lista rutyn zwraca te same ciężary (np. `52.163`) i typy zestawów; obciążenie odczytami: 16 żądań na nowy program, 4 na aktualizację rutyny.

### 24.12, PR #35 po poprawkach (head 590139b), runda 2 u critical-reviewer

Trzy blokujące naprawione wg autora; ok. 1360 linii źródeł (przyjęte). **Decyzja CTO:** ocena treningów czekających w kolejce przed zmianą ręczną lub zmianą jednostki (reguły 8.7) nie wchodzi w #35 - osobne zadanie po #37/#38 (funkcja dla jednego konta w `server/domain/workouts/`: zapisuje dostawy, bierze treningi z kolejki bez względu na `not_before`, czyta i ocenia; `accept` woła ją między dotarciem do Hevy a `apply`). Gdy treningu nie da się odczytać, przyjęcie odpowiada 503. Do tego czasu luka: propozycja asystenta (TM lub preferencje) przyjęta, gdy trening tego boju jest jeszcze w kolejce, czyni trening `stale` zamiast wyprzeć propozycję. Zadanie numer 032.

### 24.12, PR #35 `Review 2/3: APPROVED` (critical-reviewer)

Kod przeczytany przez CTO (`accepting.py`, `finishing.py`, `opening_anew.py`). Scalenie po zielonym CI na stanie z `main`.
**Decyzja CTO (przed pierwszym prawdziwym przyjęciem, w zadaniu workera ponowień 026 b2):** przy zapisie trzymać pierwszy odczyt rutyny obok najnowszego. Dziś: zapis dotarł bez odpowiedzi, użytkownik trenuje, przyjęcie wysłane ponownie → `replaced` to plan po treningu, a rutyna sprzed zmiany (z edycjami użytkownika) nie jest w żadnym rekordzie; cofnięcie zapisałoby własny plan. Cofnięcie nie może zapisać `replaced`, które niesie plan cofanej zmiany (`routines_before` ma poprzedni plan).

PR #35 **scalony** 24.12 (CI zielone na 590139b, `main` zawarty). #37 i #38 muszą wciągnąć `main` (wspólne: `server/api/app.py`, `server/not_implemented_yet.txt`, `calculating.py`).

PR #37 **scalony** 24.12 (`Review 2/3: APPROVED`, reviewer; CI zielone na b131329). #38: autor wciąga `main`, zmienia bazę na `main`, `drain` dostaje tylko `door.account`; potem krytyczne review.

24.12 wieczór: PR #38 (head 8d93f08, baza `main`, CI zielone) w krytycznym review, runda 1 (a08ed0a). PR #39 (zadanie 033, head efee1cf, CI zielone) czeka na raport autora, potem krytyczne review. Zadanie 034 w toku. Zlecenia: 80, Fable 24.

### 24.12, PR #38 runda 1 (critical-reviewer): CHANGES REQUESTED, tylko testy

Bez błędu, złamanej reguły i niezgodności z kontraktem. Blokujące: dwa zachowania bez testu (zaliczenie liczone dla startu treningu; symulacja w funtach i `to_hevy_kg`). Autor poprawia.
Do zadania trybu automatycznego: nic tu nie przyjmuje; przyjęcie pisze do Hevy bez otwartej transakcji, a `simulate_workout` działa w jednej transakcji żądania (trzeba przebudować); `recalculate` bez treningu ocenia do 10 w jednej transakcji, tylko pierwszy na bój proponuje (pętla: oceń, przyjmij, oceń); jedno przyjęcie zmienia pozostałe propozycje; rozstrzygnąć, czy tryb automatyczny kiedykolwiek przyjmuje ręczne zaliczenie (reguła 2: akcja użytkownika zawsze pokazuje propozycję - decyzja CTO: nie przyjmuje).
Do zadania cofnięcia: `undone` nie jest zaliczalne (najpierw `recalculate`); cofnięty trening demo nie da się ocenić ponownie; `opened_at` przywrócić ze zmiany, inaczej trening jest `stale`; cofnięcie rusza program (propozycje `stale`, worker kolejkuje ich treningi); `proposal_id` wskazuje najnowszą; sprzątanie nie usuwa rekordu, który nazywa propozycja.
Do zmiany kontraktu: 422 na `track`, gdy trening nie liczy się dla tego boju.

### 24.12, decyzje po review PR #39

- Odmowa własnej bramki ponawiana przez 24 h: zostaje (kosztuje kilka odczytów, nic nie wychodzi, wdrożenie poprawki naprawia bez użytkownika).
- Zapis przyjętej zmiany przy wstrzymanym koncie: zostaje (kontrakt: `paused` wstrzymuje tylko ocenę treningów).
- **Do zadania cofnięcia (wiążące):** cofnięcie zapisuje `held_before`, nigdy `replaced`; gdy null - plan z `routines_before`. Dodać fakt w wierszu: czy jakikolwiek zapis tej zmiany wyszedł bez odmowy. Dopóki Ninety wie, że nic nie zapisało (odmowa, pełne konto, brak tokenów, nieudany odczyt), `held_before` podąża za nowszym odczytem; po ciszy zostaje pierwszy. Cofnięcie to zmiana jak każda (bramka, blokada, 24 h, worker); worker nie pisze planu cofniętej zmiany po przejęciu rutyny; rutyna `failed` może już być w Hevy - czytać przed decyzją.
- Do workera (drobne, w zadaniu cofnięcia albo porządkowym): rutyna `failed`, której ponowienie zginęło po przyjęciu przez Hevy, zostaje `failed` z blokadą - próbować raz każdy wiersz z blokadą starszą niż 15 min; testy dla 20 na rundę, 4 kont naraz i „najdawniej próbowana rutyna konta”.

### 25.12, decyzje do cofnięcia (zadanie 035), reguły 8.7 uzupełnione na `main` (810d659)

- Cofnięcie otwiera na nowo boje, których rutynę zapisuje z powrotem (przy cofnięciu i przy zapisie). Wyjątek: trening, którego zmianę cofnięto, przy `recalculate` na żądanie użytkownika jest oceniany z `opened_at` sprzed cofniętej zmiany, dopóki bój stoi tam, gdzie stał przed nią (cykl, tydzień, TM). **Do zatwierdzenia przez Dawida razem z resztą 8.7.**
- Dla rutyny, której przed zmianą nie było (`held_before` null), cofnięcie zapisuje plan silnika dla programu sprzed zmiany; rutyna zostaje (Ninety nie usuwa).
- PR #42 (część 1: kształt rutyny, `may_have_written`, migracja 0009; head dae6f92, CI zielone): krytyczne review po zwolnieniu miejsca. Staging: czy Hevy dopisuje pola zestawu pominięte w żądaniu (wtedy każda rutyna wyglądałaby na zmienioną); zaokrąglanie ułamkowych powtórzeń/metrów/sekund.

### 25.12, PR #43 (`undo_last_change`, head 6e0506d, CI zielone) w krytycznym review, runda 1 (a1d0160)

Ok. 460 linii źródeł, 855 testów, migracja 0010 (`program_routines.written_routine`). Odstępstwo autora do oceny w review: gdy Hevy nie trzymało planu sprzed zmiany (wcześniejsza zmiana nigdy nie zapisana), cofnięcie zapisuje plan silnika sprzed zmiany, nawet jeśli cofana zmiana nigdy nie czytała rutyny. Ograniczenia: po cofnięciu ręcznego zaliczenia trening nie da się zaliczyć ręcznie ponownie (`can_count` w kontrakcie wymaga otwarcia boju przed treningiem) - do zmiany kontraktu; `dry_run` mówi `stale` tam, gdzie `recalculate` zaliczy - **decyzja CTO: `dry_run` ma mówić to samo co `recalculate`** (poprawka w rundzie albo osobno). Zlecenia: 106, Fable 36 (spike projektu serwera MCP, agent Plan na Fable: autoryzacja MCP). Zatrzymany osierocony proces testów z zakończonego zadania 027 (PID 11302, 12,5 h).

### 25.12, PR #40 runda 2 (reviewer): CHANGES REQUESTED, runda 3 ostatnia

1. **Podwójne kliknięcie lub podwójne dotknięcie „Accept” zapisuje do Hevy** (przycisk drugiego kroku pojawia się w miejscu pierwszego) - łamie dwa kroki, na których stoi reguła 2. Było już w rundzie 1, recenzent to przeoczył. Polecenie CTO: w drugim kroku nieszkodliwa kontrolka stoi w miejscu pierwszego przycisku, potwierdzająca nie reaguje na naciśnięcie rozpoczęte przed jej pokazaniem; to samo sprawdzić i naprawić dla każdej dwukrokowej kontrolki (odrzucenie, „Sign out everywhere”) - **„Sign out everywhere” i „Reject” są już na `main`; jeśli mają tę samą lukę, poprawka wchodzi tym PR-em.**
2. „Tried again” mówi nieprawdę, gdy próba się udała, a odczyt zmiany potem zawiódł.
PR #44 (tryb automatyczny, head 627b1eb, CI zielone) czeka na raport autora.

### 25.12, staging przed pierwszym prawdziwym cofnięciem (z review PR #43)

PUT z rutyną użytkownika przyjęty tak, jak wysłany (własny tytuł, typy `failure` i `dropset`, zakres powtórzeń także jednostronny, dystans, czas, custom metric, kilka przypiętych notatek, ćwiczenie bez notatek); co Hevy robi z tym, czego nie wysyłamy (przerwy, supersety, notatki rutyny); czy odpowiedź dopisuje pola zestawu pominięte w żądaniu; kolejność przypiętych notatek; utworzenie bez jednostronnego zakresu + aktualizacja z nim; limit żądań przy czterech aktualizacjach naraz.

### 25.12, PR #44 runda 1 (critical-reviewer): CHANGES REQUESTED, tylko testy

Recenzent nie zdołał zmusić serwera do przyjęcia czegoś niedozwolonego. Blokujące: dwa zachowania bez testu (dwa konta automatyczne w jednej rundzie; `simulate_workout` bez otwartej transakcji przy zapisie do Hevy). Autor poprawia.
**Decyzja CTO (do następnej zmiany kontraktu, zmiana tekstu i zachowania razem):** trening odrzucony lub cofnięty przez użytkownika nie jest przyjmowany automatycznie przy `recalculate` - pokazuje propozycję. Dziś kontrakt mówi inaczej i kod idzie za kontraktem.
**Ekran ustawień aplikacji musi powiedzieć przed włączeniem trybu automatycznego:** po każdym treningu z rutyny Ninety, który rusza bój, Ninety przepisuje następną sesję tego boju w Hevy w ciągu sekund, bez podglądu; trening z brakującymi powtórzeniami albo źle zalogowany też jest przyjmowany; nadal pytają: ręczne zaliczenie, pominięcie, TM, preferencje, jednostka, program, wszystko od asystenta; kiedy nie przyjmuje (wstrzymane, Hevy niedostępne, propozycja czekała przed włączeniem, trening oceniany ponownie później) - zostaje propozycją na zawsze; `recalculate` i symulacja piszą od razu; wyłączenie zatrzymuje przyjmowanie od razu, ale przyjęta zmiana jest dokańczana; każdy automatyczny zapis jest w logu zmian jako zastosowany przez Ninety i da się go cofnąć; może odtworzyć rutynę Ninety usuniętą w Hevy.

### 25.12, PR #40 po trzech rundach: decyzja CTO

`Review 3/3: CHANGES REQUESTED`: „Tried again” zamknięte; podwójne naciśnięcie naprawione tylko częściowo - gdy strona przesuwa się między naciśnięciami, przycisk wykonujący ląduje pod wskaźnikiem (przyjęcie po komunikacie o zmienionym skutku przy 320-390 px; „Sign out everywhere” przy dole ekranu - podwójne dotknięcie zakończyło wszystkie sesje). **Decyzja: nie scalam; reguła 2 nie podlega cięciu.** Autor poprawia w `TwoSteps` (przycisk wykonujący nie przyjmuje naciśnięć wskaźnikiem ani dotykiem przez co najmniej 700 ms po pokazaniu kroku i to pokazuje; krok nie zmienia wysokości nad przyciskami i nie przewija strony). Potem ten sam recenzent sprawdza wyłącznie te przypadki (odstępstwo od limitu trzech rund: weryfikacja jednej poprawki, nie czwarta pełna runda; komentarz `Verification after Review 3/3`).
Nie do sprawdzenia bez fizycznego telefonu: prawdziwe dotknięcia palcem, zoom po podwójnym dotknięciu, przewijanie z bezwładnością, pasek adresu zmieniający rozmiar strony, czasy kliknięć iOS Safari, VoiceOver/TalkBack. **Do testów ręcznych Dawida na telefonie.**

### 25.12 rano: PR #40 poprawka podwójnego naciśnięcia (head 269e7f6, CI zielone), weryfikacja u recenzenta

`TwoSteps`: przycisk wykonujący nie przyjmuje naciśnięć myszą ani dotykiem, dopóki nie minie 1000 ms bez żadnego naciśnięcia na stronie; wczesne naciśnięcie nic nie robi i zaczyna oczekiwanie od nowa; stan widoczny i ogłaszany; klawiatura i kliknięcie bez wskaźnika bez oczekiwania; komunikat o zmienionym skutku zostaje do decyzji; fokus nie przewija strony. Ok. 1075 linii źródeł (przyjęte).
**Do zlecenia (porządki, `.github/`, `README.md`, `Makefile`):** limity czasu zadań CI - `app` 8 min 35 s z 10, `server` ok. 8 z 10; README: trzy usługi (`judge_workouts`, `finish_changes`, codzienne `clean_up` usuwające też konta po 30 dniach), `make worker`; kolejność wdrożenia: migracje przed kodem (0011).
PR #46 runda 1: CHANGES REQUESTED - decyzja CTO: każda odrzucona propozycja treningu (także asystenta) wyklucza automatyczne przyjęcie przy ponownej ocenie.

### 25.12, PR #45 runda 1 (critical-reviewer): CHANGES REQUESTED, dwie drobne uwagi

Usunięcia nie dało się złamać. Blokujące: zdanie w `docs/CONVENTIONS.md` („żadnego połączenia, gdy Hevy odpowiada”) nie jest już prawdą - jest jedno połączenie poza pulą na blokadę; brak testu filtra konta w decyzji o wierszu (a) cofnięcia. Pomiar: wszystkie tory pełne (14 przyjęć + 15 czytających, Hevy 0,4 s) → 10 żądań w Hevy naraz, najwyżej 35 połączeń (limit 40), pula najwyżej 24 z 30. Autor poprawia.
**Strona prywatności o usunięciu (z review):** usunięcie konta kasuje od razu i nieodwracalnie wszystko, co Ninety trzyma (tokeny i ID użytkownika Hevy, program, propozycje, log zmian z zapisaną treścią rutyn, kopię rutyn i rekordy własności, rekordy treningów, zapisane żądania webhooka, ustawienia, sesje, niedokończone logowania); to samo dzieje się samo 30 dni po utracie dostępu do Hevy, chyba że użytkownik zaloguje się ponownie; w Hevy nic nie jest usuwane ani zmieniane; tokeny Hevy są kasowane po stronie Ninety, ale nie unieważniane w Hevy (brak udokumentowanego sposobu) - dostęp odbiera się w Hevy; Hevy może dalej ogłaszać treningi, Ninety je odrzuca bez zapisu; zapis wysłany przed usunięciem może jeszcze zostać wykonany przez Hevy; ponowne logowanie = nowe, puste konto; logi serwera trzymają numer konta i fakt usunięcia; **kopie zapasowe bazy - do ustalenia z Dawidem (wspólny Postgres na Railway)**.

### 25.12, scenariusze testów ręcznych na `main` (commit 9a2a8dc, `docs/manual-tests/`)

Osiem scenariuszy: logowanie, pierwszy program i pierwszy zapis, po treningu (z trybem automatycznym), niepełny trening, cofnięcie, podgląd bez logowania, tryb demo, usunięcie konta. Każdy krok ma wykonawcę (`agent` albo `owner`). Część kroków zakłada ekrany jeszcze niezbudowane (ustawienia, lista treningów z akcjami, symulacja, usunięcie konta w aplikacji) - scenariusz powstaje przed implementacją. Wyniki: „not run yet” - nic nie zostało wdrożone.
W toku: 039 (cofnięcie w aplikacji), 041 (nagłówki), spike MCP. Następne zadania aplikacji: ustawienia + usunięcie konta + strona prywatności; lista treningów z akcjami (`recalculate`, ręczne zaliczenie, symulacja w demo).

### 25.12, spike MCP zakończony: `design/mcp.md` na gałęzi `internal`

Zweryfikowane: specyfikacja MCP **2026-07-28** (bez sesji protokołu i bez `initialize`; DCR zdeprecjonowane na rzecz Client ID Metadata Documents; `iss` w odpowiedziach autoryzacji), SDK Pythona `mcp` **2.4.1**. Projekt: Streamable HTTP pod `/mcp` w procesie API, bez stanu; Ninety jako własny serwer autoryzacji (ekran zgody w aplikacji web, bo sesja użytkownika istnieje tylko tam; token = sesja `assistant` związana z `/mcp`, 30 dni, bez refresh; PKCE S256; lista dozwolonych hostów klientów); dziewięć narzędzi odczytu = operacje kontraktu; pięć PR-ów (kontrakt, sesje i granty z migracją 0012, endpointy OAuth, `/mcp`, ekran w aplikacji), trzy do krytycznego review.
**Znalezisko:** asystent z włączonym `mcp_writes` mógłby przyjąć pierwszą zmianę konta (kontrakt: „any proposal that exists”) - dziś nie do wykorzystania (nic nie tworzy sesji `assistant`), zamykane zadaniem 042.
**Rozbieżność z briefem do decyzji Dawida:** brief (zakres 7) wymienia narzędzia `get_program`, `preview_next_session`, `explain_weight`, `list_changes`, `propose_training_max`; projekt proponuje nazwy operacji kontraktu i porzuca `preview_next_session` i `explain_weight` jako „liczące”. Stanowisko CTO: zakres zobowiązany obowiązuje - pięć narzędzi z briefu zostaje (dwa „porzucone” to cienkie wybory z odpowiedzi `read_program`, bez arytmetyki), a pozostałe odczyty dochodzą pod nazwami operacji.
**Pytania do Dawida (z rekomendacją):** (1) które asystenty w dniu 1 - Claude i ChatGPT (brief); nie da się stąd sprawdzić, jak się rejestrują - potrzebne przed PR-em z endpointami OAuth; (2) ekran zgody w aplikacji web - tak; (3) lista dozwolonych hostów klientów na start - tak; (4) token 30 dni bez refresh w fazie odczytu - tak.

### 25.12 przedpołudnie

- **PR #49** (nagłówki): `Review 1/3: APPROVED` (reviewer). Decyzja CTO przed scaleniem: usunąć `Cross-Origin-Opener-Policy` ze stron - logowanie wychodzi do Hevy i wraca, a weryfikator jest w pamięci karty; przeglądarka podmieniająca grupę kontekstów (znany błąd Firefoksa) mogłaby oddać pustą pamięć i zepsuć logowanie; nagłówek daje niewiele (aplikacja nie otwiera okien). Wrócić do niego po sprawdzeniu logowania w Firefoksie i Safari na wdrożeniu. **Testy ręczne Dawida: zalogować się raz prawdziwym Hevy w Firefoksie i w Safari; obejrzeć aplikację w obu.**
- **PR #50** (pierwsza zmiana tylko przez użytkownika): runda 1 `CHANGES REQUESTED` (critical-reviewer) - asystent nadal mógł spowodować pierwszy zapis (pierwsza zmiana z samymi nieudanymi rutynami, bez kopii; potem pominięcie od asystenta). Decyzja CTO: asystent odmawiany, dopóki `first_change` albo konto nie ma kopii; to samo sprawdzić w cofnięciu. Autor poprawia.
- **PR #48** (cofnięcie w aplikacji): review rundy 1 w toku.
- **Dysk:** przydział prawie wyczerpany (5,9 GB wolne); usuwam klony recenzentów scalonych PR-ów ze scratchpadu (ok. 30 GB), zostają klony #48, #49, #50. Skrypty i logi review (`rvNN/`) zostają.

### 25.12, MCP: ustalenia po wyszukiwaniu (dodatek w `design/mcp.md`)

Claude i ChatGPT obsługują Client ID Metadata Documents (oraz DCR i klienta predefiniowanego). Adresy powrotu: Claude `https://claude.ai/api/mcp/auth_callback` (Claude Code: loopback); ChatGPT przy poprawnym `iss` (RFC 9207) używa stałego `https://chatgpt.com/connector_platform_oauth_redirect` i odrzuca odpowiedź bez `iss`, gdy metadane go ogłaszają. Źródło: streszczenia stron dokumentacji z wyszukiwarki, strony nieotwierane stąd - do potwierdzenia na pierwszym prawdziwym żądaniu. Decyzje CTO: CIMD + lista hostów, `iss` zawsze, bez DCR; pięć narzędzi z briefu pod ich nazwami (dwa jako wybór pól z `read_program`), pozostałe odczyty pod nazwami operacji; `ninety:propose` od początku (bo `propose_training_max` jest w zakresie zobowiązanym).

### 25.12, PR #48 runda 1 (reviewer): CHANGES REQUESTED

Cofnięcie działa od końca do końca, żadna reguła niezłamana. Blokujące: odmowa cofnięcia, gdy zmiana nie jest już ostatnia, nic nie mówi (przyciski znikają, następne zdanie to „This change has nothing left to write into Hevy.”). Decyzje CTO: „Sign out” ignoruje naciśnięcie tylko wtedy, gdy naciśnięcie zaczęło się gdzie indziej w ostatnich 500 ms (dziś stuknięcie po przewinięciu nic nie robi, a sześć stuknięć co 600 ms nigdy nie wylogowuje); starsza zmiana obok nowszej nie mówi „still writing”. Autor poprawia.
Do serwera (tekst): zdanie 503 przy cofnięciu/przyjęciu „Nothing was changed” → „Your program was not changed” (czekający trening mógł zostać oceniony).
Do ekranu ustawień (następne zadanie aplikacji): `PUT /settings` zastępuje wszystkie trzy przełączniki - czytać tuż przed wysłaniem; tryb automatyczny nigdy nie przyjmuje tego, o co poprosił użytkownik lub asystent; usunięcie konta przez `TwoSteps`.
Atrapa Hevy w testach przeglądarkowych raportuje tylko tytuły rutyn oraz ciężary i powtórzenia - przywracanie ćwiczeń i notatek przy cofnięciu sprawdzają testy serwera, nie przeglądarkowe.

### 25.12 południe

- **PR #50 scalony**; `docs/ARCHITECTURE.md` uzupełnione przez CTO o przyjęte ograniczenie.
- **PR #51** (kontrakt MCP): runda 1 `CHANGES REQUESTED` (critical-reviewer), dwie uwagi po jednym zdaniu. Decyzje CTO: `redirect_uri` = adres, pod który przeglądarka zostanie wysłana, z portem; dwa nieaktualne zdania poprawiane już w tym PR-ze. Listy wiążące dla części B, endpointów OAuth i ekranu zgody dopisane do `design/mcp.md`. Przyjęte ryzyko: atak linkiem z cudzym uchwytem, jak w zwykłym OAuth.
- **PR #48** (cofnięcie w aplikacji): runda 2 w toku.

### 25.12 po południu: trzy PR-y w review

- **PR #52** (045, drobiazgi serwera; head 225850e): `Review 1/3` u reviewer. Dwa zdania 503 pod jednym kodem (Hevy nieosiągalne / nie każdy czekający trening oceniony).
- **PR #53** (044, ustawienia, usunięcie konta, strona prywatności; head 815d5d2, `app` 12 min 33 s): `Review 1/3` u reviewer. 684 linie źródeł. Strona nadal szkic; operator, kontakt, region, kopie zapasowe - **Dawid**. Pytania do Dawida: czy strona ma mówić o logach serwera (trzymają ID konta; jak długo host trzyma logi?); „czyszczone raz dziennie” wymaga zaplanowanej usługi sprzątania na wdrożeniu.
- **PR #54** (043 B1, tabele żądań i grantów, sesja asystenta, migracja 0012; head d0575ea): krytyczne `Review 1/3` (a1d0160). 469 linii źródeł, 82 testy. Po rundzie: stały porządek zakresów, `store_request` sam odrzuca nieznany zakres. B2 (trasy) gotowe lokalnie.
Zlecenia: 109, Fable 37.

### 25.12: PR #54, krytyczne `Review 1/3: CHANGES REQUESTED` (d0575ea)

Dwa blokujące, oba przyjęte, poprawki zlecone autorowi (ab9bf69):
1. Decyzja nakładająca się na „wyloguj wszędzie” zostawiała działające zatwierdzenie (trzy przeploty A/B/C). Decyzja: `decide_request` dostaje sesję decydującą; decyzja i wylogowanie biorą blokadę konta jako pierwszą instrukcję; decyzja dowodzi pod nią, że sesja istnieje.
2. `store_request` nie był bramą dla adresów (`\@`, userinfo, białe znaki, fragment), a `redirect_address` przekodowywał zapisany adres. Decyzja: adres tylko ASCII, bez białych znaków, backslasha, userinfo, fragmentu; `redirect_to` = zapisany adres bajt w bajt + parametry odpowiedzi.
Sugestie wzięte w tej samej rundzie: zakresy (nieznane odrzucane w funkcji, stały porządek, bez duplikatów), granice `state`/`client_id`/challenge/`resource`, kształt weryfikatora PKCE, nazwa bez białych znaków na brzegach, flush, złożony klucz obcy sesja-grant w jednym koncie.
Trzymało się (79 mutacji, 72): kod jednorazowy przy 10 równoległych wymianach, rozdzielenie tokenów MCP i REST w obie strony, nic z sekretów w logach, migracja w górę/w dół.
Do briefów B2 / OAuth / `/mcp`: listy recenzenta w komentarzu PR #54 (token endpoint zatwierdza transakcję przy odmowie; limit na nieuwierzytelnionym endpoincie; `/mcp` tylko `find_access`; zapis przez narzędzie sprawdza dostęp ponownie w transakcji).
Zlecenia: 110, Fable 38.

### 25.12: PR #53, `Review 1/3: CHANGES REQUESTED` (815d5d2)

Blokujące: jedno fałszywe zdanie przy usuwaniu konta („zapis do Hevy jest najpierw kończony” - nie jest; zmiana czterech rutyn może zostać w połowie). Zlecone autorowi (a934971) razem z: dwoma zdaniami trybu automatycznego (pominięta seria jest wstrzymywana, nie przyjmowana; propozycja asystenta - prawda zależy od `mcp_writes`), trzema liniami strony prywatności (logi z numerem konta, adres IP do limitu zapytań; czas trzymania logów przez hosta - **Dawid**), testami dwóch niepilnowanych strażników.
Trzymało się: 18 kombinacji przełączników, usunięcie konta end to end, każda liczba strony prywatności zgodna z kodem, 29/32 mutacji.
Następne zadania:
- **Serwer**: test porównujący tabelę retencji aplikacji ze stałymi serwera (nic tego dziś nie pilnuje); `update_settings` zastępuje trzy przełączniki bez wersji - wąska luka między odczytem a zapisem.
- **Ekran treningów**: `held` ma też `paused`, `awaiting_decision`, `no_program`; `can_count`/`can_recalculate` z API; przy trybie automatycznym przeliczenie może zostać od razu zapisane - powiedzieć przed przyciskiem; `queued` ≠ `failed`; luka po 14 dniach jest normalna.
- **Ekran zgody**: zatwierdzenie w dwóch krokach; nie może brzmieć, jakby samo pozwalało na zapis; zmienić oba teksty „żaden asystent nie może się jeszcze podłączyć”.
Zlecenia: 111, Fable 38.

### 25.12: PR #54 scalony (e9accc4), migracja 0012 na `main`

`Review 2/3: APPROVED` (critical-reviewer a1d0160), CI zielone na 4c7f7b0; przeczytałem `assistant_requests.py`, `assistant_grants.py`, zmiany w `sessions.py`. Runda 2: 150 przebiegów decyzja vs wylogowanie i 60 przebiegów czterech transakcji naraz - nigdy żywego tokenu, bez zakleszczeń; 2187 adresów przez parser, 854 przyjęte, Chromium czyta każdy przyjęty jako ten sam host (14 nieparsowalnych: porty > 65535, zamyka się bezpiecznie); 67 mutacji, 56 wykrytych, 4 równoważne, 7 luk w testach.
Do B2 (zlecone autorowi): `state` tylko widoczne ASCII, port > 65535 odrzucany, testy siedmiu mutantów; trasa decyzji nie blokuje wiersza sesji (zmierzone zakleszczenie).
Do zadania OAuth: `store_request(resource=...)`, `NotStorable` z nazwą pola → właściwy błąd OAuth; wymagać `code_challenge_method=S256`; nie normalizować adresu z dokumentu klienta; sprawdzić na pierwszych prawdziwych żądaniach, że adresy Claude i ChatGPT przechodzą bramę; commit przy odmowie `redeem_code`; limit zapytań; jeden `iss`.
Wdrożenie: migracje teraz do 0012.
Zlecenia: 114, Fable 41.

### 25.12 wieczór: PR #55 scalony, serwer znów obsługuje cały kontrakt

`Review 1/3: APPROVED` (critical-reviewer), CI zielone na d7cac0e; przeczytałem `routes/assistants.py`. Zmierzone przez HTTP: dwie decyzje naraz 40×, decyzja vs wylogowanie 60×, decyzja vs usunięcie konta 40× - nigdy kodu do wymiany, bez 500, bez zakleszczeń; 50 mutacji, 46 wykrytych.
**Moja decyzja:** `no-store` jest tylko na odpowiedziach udanych, nie na błędach. Scalam (błędy nie niosą danych konta ani kodu), poprawka w zadaniu 048 razem z: `approve` tylko jako JSON boolean, testy czterech mutantów (`client_host` ≠ host przekierowania, DEL w `state`, wygasłe granty na liście, `created_at`).
Do briefu ekranu zgody (aplikacja): lista „co ekran musi wiedzieć” w komentarzu PR #55.
Zlecenia: 118, Fable 43.

### 25.12 wieczór: PR #56 (046, endpointy OAuth) w krytycznym review, PR #58 (047, treningi) w review

- **PR #56** (head 00123ad, ok. 500 linii źródeł, 120 testów): `Review 1/3` u critical-reviewer a1d0160. Wykonawca **nie przeczytał u źródła RFC 6749/7636/8414/8707/9207** - `www.rfc-editor.org` i `www.ietf.org` zablokowane w tym środowisku; przeczytał strony MCP 2026-07-28, szkic dokumentu metadanych klienta i szkic OAuth 2.1 z repozytoriów. Pobieranie dokumentu klienta surowym `asyncio`, bez nowej zależności; `test_what_hevy_can_be_sent.py` poszerzony o ten jeden plik (recenzent ocenia). Pytania otwarte z moim skłonieniem: `redirect_uri` przy tokenie opcjonalne (równe, gdy podane); reguła portu także dla `localhost`; `resource` dokładnym napisem; bez preflight; README z `MCP_CLIENT_HOSTS` - zlecić temu wykonawcy.
- **PR #58** (head 16371a6, 808 linii źródeł, `app` 15 min 15 s z 20): `Review 1/3` u reviewer a5071ea. Odstępstwo przyjęte: werdykt per bój, nie per seria (API nie trzyma serii). Pytania autora: „Look for new workouts” (przeliczenie bez treningu) - skłaniam się do osobnego małego zadania, bo „recalculate now” jest w zakresie; komunikat o braku akcji przy pauzie.
- **PR #57** (048): autor rozszerza `UnstoredRoute` na wszystkie routery, potem review.
- Do Dawida (opcjonalnie): dopuścić w środowisku `www.rfc-editor.org`, żeby wykonawcy i recenzenci czytali RFC u źródła.
Zlecenia: 121, Fable 44.

### 25.12 późny wieczór: PR #58, `Review 1/3: CHANGES REQUESTED` (16371a6)

Reguła 2 się trzyma (brak drogi do zapisu w Hevy bez ostrzeżenia), ale pięć blokujących, wszystkie przyjęte i zlecone autorowi (a934971): (1) kontrolki przesuwają się podczas ładowania i naciśnięcie trafia w inną akcję - **reguła**: żadnej kontrolki wysyłającej, dopóki nie przeczytano wszystkiego, co decyduje o układzie; późniejsze odczyty niczego nie przesuwają; (2) podwójne naciśnięcie wiersza listy przelicza trening - `OneStepButton` wszędzie; (3) „Judged again” przy odmowie Hevy; (4) stary podgląd po zmianie programu; (5) fałszywe zdanie „like one that you have just finished”.
**Znana luka (kontrakt):** tryb automatyczny włączony gdzie indziej między odczytem ustawień a żądaniem → przeliczenie zostaje od razu zapisane. Aplikacja nie może tego wiedzieć; zamknięcie wymaga warunku w żądaniu („tylko zaproponuj”). Na razie zapisane, nie zlecone.
Następne zadania aplikacji: „Look for new workouts” (przeliczenie bez treningu; do 10 treningów, przy trybie automatycznym kilka zapisów → to samo ostrzeżenie i dwa kroki; zdanie, że tylko treningi od utworzenia programu); ekran zgody dla asystentów.
**Maszyna zrestartowała się w trakcie review**; recenzent uruchomił ponownie `dockerd` i kontener `ninety-db-1` (wolumen nietknięty).
Zlecenia: 123, Fable 44.

**Niestabilny test przeglądarkowy (nie z PR #57):** `deleting the account by touch, at every width` w `twoStepsMoving.browser.test.ts` - przy dwóch workerach ok. połowa powtórzeń pada, także na `main`; przy jednym przechodzi. Do naprawy przez autora aplikacji razem z dzieleniem kont w testach gestów (po PR #58).

### 25.12 noc: PR #56, krytyczne `Review 1/3: APPROVED` (00123ad), ale konflikt z `main` po #57

Recenzent przeczytał RFC 6749/7636/8252/8414/8707/9207 z lustra opublikowanych tekstów (strona wydawcy zablokowana także u niego); zgodne z kodem poza brakiem `Pragma: no-cache`. 69 mutacji, 67 wykrytych. Przeczytałem `routes/oauth.py`.
Zlecone autorowi (a2ed9b8) razem z wciągnięciem `main`: `client_id` bez ścieżki / z segmentem kropkowym / z portem odrzucany; `state`, którego brama by nie przyjęła, nie jest odsyłany w błędach sprzed bramy; `Pragma: no-cache`; ścieżki ze slashem na końcu → JSON 404 (dziś 307 pod dowolny `Host`); ostrzejszy test wysyłania dla pliku pobierającego; linia README o `MCP_CLIENT_HOSTS`. Potem krótka runda 2.
**Ryzyka przyjęte (zapisane):** host z listy rozwiązujący się na adres prywatny jest pobierany - lista jest jedyną obroną; dziennik dostępu uvicorn, gdyby go włączyć, zawierałby query autoryzacji (wyłączony w `make dev` i w obrazie - **nie włączać na wdrożeniu**); bez preflight (klient przeglądarkowy działa tylko prostym GET i formularzem); brak limitu równoległych pobrań.
Do briefu `/mcp` i do pierwszego prawdziwego połączenia Claude/ChatGPT: listy w komentarzu PR #56.
Zlecenia: 124, Fable 45.

### 25.12 noc: DECYZJA DAWIDA - wszystkie podagenty tylko na Opus 5.6

Zastępuje sekcję o modelach w `BRIEF.md` (lista zadań dla Fable i próg jednej piątej już nie obowiązują). Każde wywołanie: `model: "opus"`, także krytyczne review, autoryzacja MCP i współbieżność. `critical-reviewer.md` na `main` ma `model: opus`.
**Nie wznawiać agentów uruchomionych na Fable** (wznowienie zachowuje ich model): a2ed9b8 (OAuth, `/mcp`), ab9bf69 (granty), a08ed0a, a1d0160, afe85b4 (krytyczni recenzenci). Zamiast nich nowe agenty z pełnym kontekstem w zleceniu. Na Opusie i do wznawiania: a934971 (aplikacja), ab0b09b (serwer), a736a87 (zmiany), ad3a26f (kontrakt), a5071ea, a02d2b2 (recenzenci).
Zadanie 049 A: a2ed9b8 zatrzymany w trakcie, niezatwierdzona praca została w jego worktree; kopia w scratchpadzie `wip-049a/`. Przejmuje ją nowy implementer w tym samym worktree.
Zlecenia: 127, Fable 47 (licznik zamknięty).

- **PR #58** (4d88b97): poprawki po rundzie 1, CI zielone, `app` 14 min 31 s; `Review 2/3` zlecone recenzentowi a5071ea (Opus). Niestabilny test usuwania konta: prawdziwy błąd układu na ekranie ustawień plus dwa błędy testu, naprawione tutaj. Do następnego pushu: nagłówek „Look first” → „Only look”. Teksty „no assistant can connect yet” (ustawienia, prywatność) trzeba zmienić razem z ekranem zgody.

- **PR #59** (049 A, 7d218e7): CI zielone, 288 linii źródeł, `mcp` 2.4.1; krytyczne `Review 1/3` zlecone nowemu recenzentowi na Opusie. Zestaw zgodności: porażek nie przeczytano wszystkich - recenzent ma je sklasyfikować. Następna zmiana kontraktu: `SessionToken` mówi jeszcze „once that is served”. Baza `ninety_conformance` w lokalnym Postgresie: resztka po testach, zostawiona.
- **Dawid (25.12 noc):** dać mu znać, gdy cała moja część będzie skończona; do tego czasu nie przerywać bez potrzeby. Lista: #58, 049 A i B, 050, „Look for new workouts”.
- **PR #58, `Review 2/3: CHANGES REQUESTED`** (4d88b97): trzy blokujące, przyjęte: linki stoją tam, gdzie potem pojawia się akcja, i formularz bez programu; podgląd bez odpowiedzi na ekranie; cztery nieprawdziwe zdania. Runda 3 jest ostatnia. Autor ma dodać jeden test dla całej klasy przesuwania. Do następnego małego zadania (razem z „Look for new workouts”): na stronie głównej późne odczyty przesuwają „Sign out” w miejsce „Sign out everywhere”.

### 26.12 noc: PR #59 scalony (049 A, `/mcp`)

`Review 1/3: APPROVED` (nowy critical-reviewer na Opusie, aabb34b), CI zielone na 7d218e7; przeczytałem `routes/mcp.py`, `mcp/tools.py`, `app.py`. 1500 przeplecionych wywołań sześciu kont bez pomyłki; zestaw zgodności bez wad (jedna świadoma odmowa: `Origin`); 69 mutacji, 60 wykrytych, sześć luk do części B. Część B zlecona temu samemu implementerowi (a9a5236), aneks w `briefs/049-mcp-endpoint.md`.
**Pierwsze wdrożenie, `/mcp`:** `POST /mcp` bez tokenu = 401; 421 znaczy, że proxy zmienia `Host`, i wtedy potrzebna jest zmiana w kodzie (`validate_host=False`); `PUBLIC_URL` bez portu; `resource` i `issuer` porównać znak po znaku; `/mcp/` = JSON 404; po podłączeniu sprawdzić, czy klient nie wysyła `Origin` (403), o jakie zakresy prosi, i że po zakończeniu dostępu dostaje 401; przejrzeć log.
- **26.12 00:32-00:43 UTC, pomyłka między wykonawcami:** implementer 049 B uruchomił skrypt mutacji wykonawcy 050 (wspólny scratchpad, ta sama nazwa `mutate.py`) na jego worktree. Przerwane, pliki przywrócone według niego; wykonawca 050 (a62c6e9) ma sprawdzić diff i powtórzyć testy z tego okna. **Reguła do każdego zlecenia:** pliki robocze tylko w `scratchpad/<zadanie>/`, praca zatwierdzana lokalnie na bieżąco.
- **PR #60** (049 B, 1d0a78a): CI zielone, 11 narzędzi, 368 linii źródeł; krytyczne `Review 1/3` u aabb34b (Opus). Do rozstrzygnięcia po review: czy odczyty mają brać blokadę konta (skłaniam się: wystarczy blokada współdzielona na wierszu sesji). Przyjęte: domyślny `limit` 5 dla zmian i propozycji, `explain_weight` po `track`.

### 26.12 noc: PR #60 scalony, serwer MCP kompletny (faza odczytu + `propose_training_max`)

280 wyścigów z odbieraniem dostępu bez zapisanej propozycji i bez 500; 48 mutacji, 45 wykrytych; przeczytałem `mcp/tools.py`.
**Rozstrzygnięte:** odczyty też biorą blokadę konta. Moja propozycja (tylko wiersz sesji) dawała zakleszczenie z „wyloguj wszędzie” w 30 z 40 rund. Pod blokadą konta nic nie czeka na Hevy.
Zmierzone: zapętlony asystent spowalnia przyjęcie zmiany z 0,9 s do 5,3 s → zadanie 052.
**Pierwsze prawdziwe połączenie, dodatkowo:** jak klient znosi `tools/list` (103 KB); połączenie tylko z `ninety:read`, potem prośba o nowy TM (klient powinien poprosić o oba zakresy); czy asystent mówi, że zmiana czeka w aplikacji; czy sam nie powtarza propozycji; czy na demo mówi o wagach przykładowych.
- **PR #61** (050, fb7f76f): CI zielone, `app` 14 min 18 s, 626 linii źródeł; krytyczne `Review 1/3` zlecone nowemu recenzentowi (Opus). Pomyłka z worktree: autor sprawdził pliki, nic nie zginęło, testy powtórzone. Przyjęte: lista na osobnej stronie `/settings/assistants`; ponowna decyzja tylko po 429/401. Do małego zadania: wpis retencji `assistantRequestMinutes: 10` w aplikacji razem z testem serwera; dwie nowe akcje dwukrokowe do wspólnych list gestów (po #58). Do sprawdzenia na wdrożeniu: przejście z https na `http://127.0.0.1`.
- **PR #58** (c761dc0): poprawki po rundzie 2, CI zielone, `app` 16 min 1 s; `Review 3/3` (ostatnia) u a5071ea. Autor dosyła jeden commit z nagłówkiem podglądu. Do małego zadania aplikacji (051), po scaleniu #58 i #61: „Look for new workouts”; „Sign out” na stronie głównej; przełączniki ustawień wchodzące późno nad linki; `assistantRequestMinutes`; dwie akcje asystentów we wspólnych listach gestów.
- **PR #62** (052, e44473c): CI zielone, 75 linii źródeł; krytyczne `Review 1/3` u aabb34b. Zapętlony asystent: przyjęcie zmiany 3,2 s → 1,7 s, odczyt programu 0,39 s → 0,21 s (ta sama maszyna, przed/po).

### 26.12: PR #61, krytyczne `Review 1/3: CHANGES REQUESTED` (fb7f76f)

**Prawdziwy błąd bezpieczeństwa:** decyzja brała uchwyt z `sessionStorage`, a ekran z odczytu; po „wstecz” (bfcache) zatwierdzenie żądania A zatwierdzało B z szerszym zakresem. Decyzja: wysyłany jest wyłącznie uchwyt żądania z ekranu. Do tego nieprawdziwe zdania o możliwościach asystenta po #60 i o wylogowaniu. Zlecone autorowi (a62c6e9). Recenzent rundy 2: ae019f2.
Sprawdzone: https → `http://127.0.0.1` w Chromium 159 działa bez pytania. **Na wdrożeniu:** Safari iOS (powrót z logowania Hevy do tej samej karty; wstecz między dwoma żądaniami), Chrome z oknem przy asystencie lokalnym, odpowiedź hostingu podczas wydania.
- **PR #62** `Review 1/3: APPROVED` (e44473c). Autor dosyła trzy drobiazgi (test kolejności miejsc, zdanie o demo, test zależny od czasu importu); potem czytam różnicę i scalam bez kolejnej rundy. Znane: przyjęcie propozycji usuniętej w międzyczasie pokazuje w aplikacji samo „Not Found” → do małego zadania aplikacji.
- **PR #58, `Review 3/3: CHANGES REQUESTED`** (c761dc0). **Moja decyzja po trzeciej rundzie:** zostały dwa nieprawdziwe zdania, żadne nie prowadzi do zapisu ani utraty danych i nie łamie zasad nienaruszalnych; autor poprawia je razem z nagłówkiem, z testami; czytam różnicę względem c761dc0 i scalam bez czwartej rundy.
- **PR #63** (053, podział testów `app` na 3 części, 10bb226): pierwszy przebieg zielony, czekam na raport z dowodami czerwonych przypadków.
- **PR #61** (bc7dea1): poprawki po rundzie 1, CI zielone, `app` 8 min 50 s; krytyczne `Review 2/3` u ae019f2. Znaleziony przy okazji starszy błąd (strona z bfcache trzyma stary token, 401 wylogowuje nową sesję) → punkt 8 zadania 051.
- **Do zapamiętania przy każdym nowym narzędziu z `ninety:propose`:** zdanie na ekranie zgody mówi tylko o nowym TM; nowe narzędzie wymaga zmiany zdania i decyzji o istniejących dostępach (30 dni).
- Punkt 8 zadania 051 (stary token po „wstecz”) ma pierwszeństwo: w rzadkim przypadku strona działa na poprzednim koncie.
- **PR #64** (051, część 1: „Look for new workouts” i drobiazgi; acf64cb): CI zielone; `Review 1/3` u a5071ea. Część 2 (punkty 5, 6, 8, 9: strony z „wstecz”) w osobnym PR-ze tego samego autora, w toku.
- **PR #65** (051, część 2, `task/054-restored-pages`, 2356d10): CI zielone, 51 linii źródeł; krytyczne `Review 1/3` u ae019f2. Przyjęte: wylogowanie na osobnym ekranie `/access` (#64); „szukaj nowych” sięga 10 najnowszych treningów w Hevy, starsze niedostępne bez zmiany API; stara sesja przy zmianie konta żyje na serwerze do 30 dni, gdy żądanie jej zakończenia się nie uda. Drugi scalany PR będzie miał mały konflikt w listach gestów.
- **PR #64, `Review 1/3: CHANGES REQUESTED`** (acf64cb): jedno blokujące - przy nieodczytanych ustawieniach drugi krok „Delete account” otwiera się w miejscu „Read my settings again” i naciśnięcie usuwa konto. Reguła dla całej klasy: drugi krok nigdy nie otwiera się tam, gdzie wcześniej dało się nacisnąć coś innego. Reszta potwierdzona (reguła 2, nic nie liczone podwójnie).
- **PR #65, krytyczne `Review 1/3: CHANGES REQUESTED`** (2356d10): obudzona strona jest ukryta, ale praca zaczęta przed uśpieniem szła dalej na stare konto (przełącznik ustawień zapisany na koncie X przy zalogowanym Y). Decyzja: jedna brama w kliencie API - żądanie wychodzi tylko z sesją, którą karta ma teraz; porzucone logowanie niczego nie zapisuje. Przejmuje a62c6e9 (autor #61), bo a934971 poprawia #64.
- **PR #64** (8b5513d): poprawione wraz z klasą (puste miejsce na drugi krok w każdym `TwoSteps`); `Review 2/3` u a5071ea. Koszt: ok. 90 px pustego miejsca pod akcjami dwukrokowymi - recenzent ocenia wygląd.

### 26.12: ocena wyglądu aplikacji (moja, ze zrzutów 390 px)

Puste miejsce pod akcjami dwukrokowymi czyta się jak zwykły odstęp między sekcjami; przyjmuję (chyba że recenzent #64 pokaże inaczej). Poważniejsze: **aplikacja wygląda jak szkielet** - czerń i biel, same akapity i listy, ekrany treningów i ustawień to ściany tekstu na kilka wysokości telefonu. Zdania są prawdziwe, ale jest ich za dużo naraz. Potrzebny osobny etap przed bramką: kierunek wizualny (otwarta decyzja Dawida), hierarchia, skrócenie tekstów z rozwijaniem szczegółów, bez ruszania reguł układu (`places`, `secondSteps`). Powiedzieć Dawidowi w podsumowaniu; w oszacowaniu z 25.12 tego nie było.
- **PR #65** (97d8b5d, autor a62c6e9): jedna brama w `api/client.ts`, porzucone logowanie niczego nie zapisuje; zmierzone: ze starą sesją nie wychodzi nic (przedtem m.in. `PUT /settings`, `accept`). CI zielone. Krytyczne `Review 2/3` u ae019f2.
- **PR #65, `Review 2/3: APPROVED`** (97d8b5d). Autor wciąga `main` (konflikt z #64 w listach gestów); potem czytam różnicę i scalam. **To ostatnia rzecz z listy dla Dawida.** Maszyna zrestartowała się ok. 12:34 UTC; recenzent uruchomił `dockerd` i `ninety-db-1`.
- **PR #65 scalony** (1c82356). Zakres do bramki jest w kodzie w całości; żaden scenariusz ręczny nie był uruchomiony, nic nie rozmawiało z prawdziwym Hevy. Teraz blokuje: baza `ninety`, aplikacja OAuth w Hevy, trzy sekrety (Dawid). Pytanie do Dawida: kierunek wyglądu.
