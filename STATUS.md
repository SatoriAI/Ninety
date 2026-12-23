# STATUS

Ostatnia aktualizacja: 23.12.2026 (sesja 1).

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
| 001 | Szkielet repo i bramka `make check` (`briefs/001-repo-skeleton.md`), punkty 1-5 | B/C | Opus | gotowe lokalnie: `task/001-repo-skeleton` a427c6d, 692 linie (ponad limit 400; przyjęte jako jednorazowy szkielet), PR #1 (szkic), review 1/3 w toku |
| 001b | CI, szablon PR, Dependabot, sekcja Commands (punkty 6-7) | B | Opus | gotowe lokalnie: `task/001b-ci` 1279bd4, PR #2 (szkic, baza: gałąź 001), review 1/3 w toku |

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

Zadania zlecone: 4 (001 podzielone na 001 i 001b przez wykonawcę). Na Fable: 0.

## Następne trzy kroki

1. Po review: poprawki, scalić PR #1, potem #2 (zmienić bazę na `main`, sprawdzić pierwszy bieg CI).
2. Po `RULES-531`: przekazać Dawidowi listę decyzji; zlecić typy silnika i `server/openapi.yaml` (Fable).
3. Po 001: szkielet stagingu (Railway, `/health`, odbiornik webhooka, robocza strona prywatności) i szkielet Expo.
