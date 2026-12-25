# The preview without signing in

**Needs:** nothing. This is what a person without an allowed Hevy account can use.

| # | Who | Step | Expected |
| --- | --- | --- | --- |
| 1 | agent | Open the preview address in a fresh browser profile. | The form with sample numbers; no request to Hevy; no cookie, no token stored. |
| 2 | agent | Ask for the week with the samples, in kg and in lb, weeks 1 to 4. | Four routines each time; every weight carries its explanation; the text on screen equals the API's answer character for character. |
| 3 | owner | On a phone: change one lift's training max and the plates; ask again. | The plan follows; rounding matches the plates; the plan is brought into view. |
| 4 | agent | Check twelve weights by hand against `docs/RULES-531.md`. | Equal. |
| 5 | agent | Enter impossible numbers (zero, a negative, a letter, a training max no plates can load). | Each refusal stands beside its field in words; what was typed stays. |
| 6 | agent | Thirty requests within a minute from one address. | 429 with `Retry-After` beyond the limit; the page says to wait. |
| 7 | owner | From the preview, sign in. | The numbers typed are in the set-up form; they are gone after a proposal is made or after signing out. |

**Result:** not run yet.
