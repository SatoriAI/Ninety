# STATUS

Ostatnia aktualizacja: 23.12.2026 (sesja 1, po scaleniu PR #5). Nic nie jest w toku; dalsza praca czeka na odpowiedzi Dawida.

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

Zadania zlecone: 7. Na Fable: 0.

## Następne trzy kroki

1. Drobne zadanie porządkowe (przy najbliższej okazji, razem z innym zadaniem aplikacji): `--bypass-lock` dla `vite preview`, czytelny błąd testu bez `EXPO_PUBLIC_API_URL`, wpis o przeglądarce w `README.md`; sprawdzić pierwszy PR Dependabota dla npm.
2. Po decyzji D15 i zatwierdzeniu `RULES-531`: typy silnika i pierwsza wersja `server/openapi.yaml` (Fable, review przez innego agenta).
3. Po projekcie Railway od Dawida: szkielet stagingu (jedna usługa podaje API i zbudowaną aplikację, `/health`, odbiornik webhooka zapisujący surowe żądania, robocza strona prywatności). Domyślnie jedna domena, bez CORS, chyba że Dawid zdecyduje inaczej.

Otwarte pytania do Dawida (zadane 23.12): D15 i zatwierdzenie reguł; projekt Railway; treść `hevyapp.com/labs/rules`; aplikacja OAuth z trzema zakresami; czy składamy wniosek o review 30.12; jedna domena czy dwie.
