# 5/3/1 rules

Status: draft, awaiting owner approval. This document is the only specification of 5/3/1 that `engine/` implements. If the code and this document disagree, the code is wrong.

Items marked **DECISION NEEDED** (D1-D21) are choices where sources differ or where the program does not say. The text around each one is written as if the recommendation were accepted, and the worked examples use the recommendations. Section 13 lists them all.

Provenance tags, explained in section 15: **[S]** seen in search excerpts of a source, **[C]** well-known convention not re-verified, **[N]** Ninety's own rule.

## 1. Terms and number handling

| Term | Meaning |
| --- | --- |
| TM | Training max. Held per lift, in the user's unit. Every percentage is a percentage of the TM, never of the 1RM. |
| e1RM | Estimated one-rep max |
| Main sets | The three percentage sets of the day |
| AMRAP, `+` | As many reps as possible, with a prescribed minimum. `5+` means at least 5. |
| Supplemental | BBB or FSL sets after the main sets |
| Slot | One lift in one week. Four slots make a week. |

- All arithmetic uses exact decimals. Binary floating point is not used anywhere, including when reading or writing JSON.
- Percentages are integers. `weight = TM x percent / 100`, exact, then rounded once (section 7). A rounded weight is never the input of another percentage.
- The user has one unit, `kg` or `lb`. TMs, increments, bar and plates are all in that unit. Kilograms appear for a pound user only at the Hevy boundary (section 7.4).

## 2. Lifts, days and routines

Four lifts, one per day, four days per week. Press and bench are **upper**; deadlift and squat are **lower**.

| Day | Lift | Group |
| --- | --- | --- |
| 1 | Overhead press | upper |
| 2 | Deadlift | lower |
| 3 | Bench press | upper |
| 4 | Squat | lower |

> **DECISION NEEDED D1: default day order.** (a) Press, deadlift, bench, squat, the order in Wendler's published templates [S]; (b) squat, bench, deadlift, press, common in spreadsheets [C]. **Recommend (a).** The order only sets names and which session is shown as next; no weight depends on it.

- Ninety creates exactly four routines, one per day, and rewrites them in place. A free Hevy account allows four routines, so no feature may need a fifth. [N]
- A routine holds, in order: warm-up sets (if enabled), the three main sets, supplemental sets (if any). Supplemental work is always the same lift as the main work.
- Four routines hold one week. Weeks are never stored in Hevy side by side.

## 3. Training max

### 3.1 Initial value

The user picks one method per lift:

| Method | Input | TM |
| --- | --- | --- |
| Tested 1RM | weight | `floor_tm(1RM x ratio)` |
| Estimated 1RM | weight, reps | `floor_tm(e1RM x ratio)` |
| Direct | TM | as entered: greater than 0, at most 2 decimal places, no rounding |

`e1RM = weight x reps x 0.0333 + weight` [S]. The constant is exactly `0.0333`, not 1/30. The e1RM itself is not rounded.

> **DECISION NEEDED D2: ratio of TM to 1RM.** (a) 90%, the original program [S]; (b) 85%, used in Wendler's later writing [S]. **Recommend (a) as the default with (b) selectable.** One ratio applies to all four lifts.

> **DECISION NEEDED D3: limits of the estimate.** The formula gives 103.33% of the weight for a single rep, and gets less reliable as reps rise. (a) Apply it to any rep count; (b) treat 1 rep as a tested 1RM (`e1RM = weight`), accept 2-10 reps, reject more than 10. **Recommend (b).**

### 3.2 Rounding of the training max

`floor_tm(x)` is the largest multiple of the TM grid that is not above `x`. The grid is **0.5 kg** or **1 lb** and does not depend on plates.

> **DECISION NEEDED D4: TM grid.** (a) Keep the exact product, such as 94.4865 kg; (b) round down to 0.5 kg / 1 lb; (c) round down to 2.5 kg / 5 lb. **Recommend (b).** It is readable in a note and costs less than 0.5 kg / 1 lb. (c) can take several percent off a light press.

`floor_tm` applies to: a TM derived from a 1RM, a reset (section 6.2), and a change of unit. It does not apply to a direct entry or to the increment at the end of a cycle.

**Changing unit** converts each TM with the factor in section 7.4, applies `floor_tm` in the new unit, and needs the user's acceptance because it changes routines. Bar and plates are chosen again, not converted. Cycle and week are kept.

## 4. The cycle

| Week | Set 1 | Set 2 | Set 3 |
| --- | --- | --- | --- |
| 1 | 65% x 5 | 75% x 5 | 85% x 5+ |
| 2 | 70% x 3 | 80% x 3 | 90% x 3+ |
| 3 | 75% x 5 | 85% x 3 | 95% x 1+ |
| 4 (deload) | 40% x 5 | 50% x 5 | 60% x 5 |

- Set 3 in weeks 1-3 is the AMRAP set. The deload week has none. [S]
- The routine carries the minimum as the rep target (5, 3 or 1) and the note marks the set as AMRAP. Whether the Hevy `rep_range` field can express "5 or more" is a question to test.
- The result of an AMRAP set is shown to the user. It never changes a weight within the cycle (section 6.3).

> **DECISION NEEDED D5: deload placement.** (a) Every 4th week, the original program [S]; (b) every 7th week: two three-week cycles, then a deload or a TM test, as in the later leader/anchor structure [S]. **Recommend (a).** (b) also needs 5's PRO weeks, a TM test week and a choice of leader and anchor templates, so it is a different program definition rather than a setting.

## 5. Warm-up and supplemental work

### 5.1 Warm-up

40% x 5, 50% x 5, 60% x 3 of TM [S], written as Hevy warm-up sets, weeks 1-3 only. In the deload week the main sets already are these percentages, so no warm-up is generated.

> **DECISION NEEDED D6: warm-up sets.** (a) Always; (b) never; (c) a preference, on by default; (d) a preference, off by default. **Recommend (c).** Warm-up sets never affect advancement.

### 5.2 Supplemental variants

One variant is active for the whole program. It can be changed at any time and applies from the next generated plan.

| Variant | Sets | Weight |
| --- | --- | --- |
| `none` | - | - |
| `bbb` | 5 x 10 | 50%, 60% or 70% of TM, the same in weeks 1-3 |
| `fsl` | 5 x 5 | Percentage of main set 1 that week: 65%, 70%, 75% |
| `fsl_amrap` | 1 x 5+ | Same as `fsl` |

> **DECISION NEEDED D7: supplemental defaults.** Sources give 50-60% as the general BBB range and 50/60/70 as a month-by-month ramp [S]. **Recommend:** variant `none` by default; BBB at 50% with 60 and 70 selectable and **no automatic ramp**; FSL as 5 x 5, with one AMRAP set selectable and a rep target of 5 in every week. An FSL AMRAP result is never used by any rule.

> **DECISION NEEDED D8: supplemental work in the deload week.** (a) None; (b) BBB reduced to 3 x 10 or a lighter load, which Wendler's BBB article suggests [S]; (c) unchanged. **Recommend (a).** It is the only option that fits every variant without inventing a percentage.

## 6. Training max progression

Progression runs once per lift, when week 4 rolls over into the next cycle. Each lift is judged on its own three slots from weeks 1-3; the deload week has no influence.

| Lift's result in weeks 1-3 (first match wins) | New TM |
| --- | --- |
| At least one slot `complete_missed` | Reset, section 6.2 |
| At least one slot `skipped` | Unchanged |
| All three slots `complete` | `TM + increment` |

### 6.1 Increment

| Group | lb | kg |
| --- | --- | --- |
| Upper | +5 | +2.5 |
| Lower | +10 | +5 |

> **DECISION NEEDED D9: metric increments.** Pound values are Wendler's [S]. (a) +2.5 / +5 kg, the usual metric reading [S]; (b) an exact conversion, +2.268 / +4.536 kg. **Recommend (a).** It is about 10% faster than the pound version.

### 6.2 Missed minimum reps

A miss is any main set in weeks 1-3 with fewer reps than prescribed, not only the AMRAP set.

> **DECISION NEEDED D10: what a miss does to the TM.**
>
> | Option | New TM | Notes |
> | --- | --- | --- |
> | (a) Re-estimate | `floor_tm(e1RM of the missed AMRAP set x ratio)` | A common reading of the book [C]. Needs a special case for 0 reps and for a miss on set 1 or 2. At a 90% ratio it cuts about 13% or more. |
> | (b) Drop 10% | `floor_tm(TM x 90%)` | Always defined, one step by hand |
> | (c) Repeat | unchanged | One excerpt attributed to Wendler says the TM is not increased after a cycle with substandard reps [S]. A TM that is too high stays too high. |
> | (d) Go back three cycles | `TM - 3 x increment` | Described on forums as the recommended reset [S, forum only] |
>
> **Recommend (b).** It has no special cases and gives a cut between (a) and (c). Several misses in one cycle cause one drop. The user may set a different TM by hand at any time.

> **DECISION NEEDED D11: when the drop applies.** (a) At the end of the cycle; (b) at once, recalculating the remaining weeks. **Recommend (a).** The app may suggest a manual TM change after a miss, but the engine does not make one.

### 6.3 AMRAP performance

Reps above the minimum do not change the TM, neither mid-cycle nor at the end of the cycle. The increment is fixed. [S for the fixed increment, C for the rest]

### 6.4 Manual change

A manual TM change takes effect in the current week, regenerates the plan for open slots, and leaves filled slots as they are, except for misses. At the end of the cycle the table above applies to the new TM. A manual change turns earlier `complete_missed` results of that lift in that cycle into `complete`, so that one miss is not corrected twice. [N]

## 7. Rounding and units

### 7.1 Loadable weights

Inputs are one bar weight `B`, used for all four lifts, and a list of plate denominations. A weight is loadable if it equals `B` plus twice the sum of any plates from the list, with repetition allowed.

When every denomination is a multiple of the smallest one, `p`, this is simply `B + k x step`, where `step = 2 x p` and `k = 0, 1, 2, ...`. This holds for both default sets:

| Unit | Bar | Plates | Step |
| --- | --- | --- | --- |
| kg | 20 | 25, 20, 15, 10, 5, 2.5, 1.25 | 2.5 |
| lb | 45 | 45, 35, 25, 10, 5, 2.5 | 5 |

The steps are counted from the bar, not from zero. With a 44 lb bar the weights are 44, 49, 54 and so on. A test invariant must therefore be "weight minus bar is a multiple of the step".

> **DECISION NEEDED D12: plate model.** (a) A list of denominations, each treated as unlimited; (b) denominations with the number of pairs owned. **Recommend (a).** Few people know the plate counts of a commercial gym. The cost is that a sparse home gym can be given a weight it cannot load.

### 7.2 Rounding mode

> **DECISION NEEDED D13: rounding mode.** No rule by Wendler was found. (a) Nearest, ties up; (b) nearest, ties down; (c) always down. **Recommend (b).** It stays closest to the percentages and resolves ties toward the lighter weight, in line with a program that starts light. (c) lowers the average load by about half a step.

`round_load(x)` is the loadable weight closest to `x`. If two are equally close, the lower one wins. If `x` is below the bar, the result is the bar.

### 7.3 Consequences

- A higher TM never gives a lower weight.
- A small increment can leave some sets unchanged from one cycle to the next. For example, 65% of 2.5 kg is 1.625 kg, less than a 2.5 kg step. This is expected.
- For a very light TM several sets can all equal the bar.

### 7.4 Kilograms sent to Hevy

Hevy stores `weight_kg` only. For a pound user the weight is calculated **and rounded in pounds**, and only then converted: `weight_kg = weight_lb x 0.45359237`. The result is quantized to the precision below, half up. It is not rounded to kilogram plates. For a kilogram user the rounded weight is sent as is.

> **DECISION NEEDED D14: precision of `weight_kg`.** 135 lb is exactly 61.23496995 kg. (a) 2 decimals: 61.23, which is 134.98904 lb and can show as 134.99; (b) 3 decimals: 61.235, which is 135.00007 lb and shows as 135 at up to 2 decimals. **Recommend (b).** With 3 decimals every multiple of 0.5 lb up to 1000 lb returns to itself at 2 decimals; with 2 decimals more than half do not.

**Question to test on staging:** does Hevy keep 3 decimals, and what does the app show for 135 lb, 185 lb and 270 lb? If Hevy truncates to 2 decimals, the display error cannot be fixed by us, and the note, which states pounds, is the reference.

## 8. Advancement

### 8.1 Model

State holds: program options, the four TMs, cycle number, week (1-4), four slots for the current week, each lift's results from weeks 1-3 of this cycle, and `opened_at` (section 8.6). A slot is `open`, `complete`, `complete_missed` or `skipped`. A filled slot also holds the workout's ID and start time.

> **DECISION NEEDED D15: what moves the program forward.** (a) **By week:** all four routines show the same week; when the last slot is filled, all four are rewritten. (b) **By lift:** each lift has its own week, and its routine moves on as soon as that session is done. **Recommend (a).** It is the program as published, and all lifts deload together. Its costs: a missed day blocks the week until the user skips it (section 8.5), and three workouts out of four fill a slot without changing any routine. (b) avoids both but lets lifts drift apart.

### 8.2 Which workouts are considered

Checks run in this order. The first that applies ends processing with the state unchanged and `advanced = False`:

1. The workout is not linked to one of the four Ninety routines: `not_ninety`.
2. It started at or before `opened_at`: `stale`.
3. The slot of that routine's lift is already filled: `duplicate`.
4. Section 8.3 gives `partial` or `off_plan`.

> **DECISION NEEDED D16: workouts not started from a Ninety routine.** (a) Ignore, with a manual "count this workout" action; (b) match any workout by exercise. **Recommend (a).** With (b), a casual bench session could advance the program. If the API turns out to have no link from workout to routine (open question 3 in `HEVY-API-NOTES.md`), (b) becomes the fallback and needs a new decision.

Only the lift that belongs to the routine is evaluated. Other exercises in the workout are ignored. If the main lift was swapped for another exercise, its sets are absent and the result is `partial`.

### 8.3 Evaluating the main sets

Compare against the plan last written to Hevy, in kilograms, with a tolerance of 0.1 kg to absorb unit conversion.

1. **Candidates:** all sets of the main lift, in workout order, across all entries of that exercise. Leave out warm-up sets, drop sets, and sets with no weight or no rep value. A recorded 0 reps stays in and counts as a failed attempt.
2. Fewer than three candidates: `partial`.
3. **Match:** choose three candidates in workout order, one for each main set, each weighing at least its prescribed weight minus the tolerance. If several choices exist, take the one with the most weights equal to the prescription (within the tolerance). If still tied, take the earliest: compare the position of the first set, then the second, then the third.
4. No such choice exists: `off_plan`.
5. All three have at least the prescribed reps: `complete`. Otherwise: `complete_missed`.
6. The AMRAP result is the weight and reps of the third matched set, as logged.

In the deload week step 5 always gives `complete`.

| Situation | Effect |
| --- | --- |
| Extra sets, extra exercises | Ignored, unless needed to complete the match |
| Heavier than prescribed | Accepted |
| Second attempt at the same weight | The first attempt counts |
| Sets done in descending order | `off_plan` |
| Warm-up or supplemental sets missing | No effect |

> **DECISION NEEDED D17: does a session with missed reps advance?** (a) Yes, recorded as a miss that affects the TM at the end of the cycle; (b) no, repeat the session. **Recommend (a).** All the work was attempted. Under (b) a TM that is too high would hold the user in the same week, and the rule in section 6.2 would never run.

> **DECISION NEEDED D18: main sets lighter than prescribed.** (a) Does not advance; the user may repeat the session or choose "count it anyway"; (b) advances as a miss; (c) advances normally. **Recommend (a).** The engine cannot tell a typing error from a deliberate light day.

> **DECISION NEEDED D19: is supplemental work required?** (a) No; (b) yes. **Recommend (a).** Progression depends only on the main sets.

**"Count it anyway"** is available for `partial`, `off_plan` and `not_ninety`. The user chooses `complete` or `complete_missed` for the slot. It is a user action and is logged.

### 8.4 Order and rollover

- Days may be done in any order within the week. The "next session" shown is the open slot with the lowest day number.
- When the fourth slot is filled, the week rolls over: 1 to 2, 2 to 3, 3 to 4. After week 4, progression runs (section 6), the cycle number goes up by one, the results are cleared and week 1 opens.
- At every rollover all four slots open and all four routines are planned again.
- There is no calendar. A week can take any number of days.
- If a write needs the user's acceptance, the rollover takes effect when it is accepted. Until then the current week stays in force and the last slot counts as filled, so a workout is never judged against numbers that were not in Hevy.

### 8.5 Skipping a day

> **DECISION NEEDED D20: skipped slots.** (a) An explicit user action that fills the slot as `skipped`; that lift's TM stays unchanged at the end of the cycle if the skip was in weeks 1-3; (b) as (a), but the TM still goes up; (c) no skipping. **Recommend (a).** A skipped deload day has no effect on the TM. All four deload days can be skipped at once to start the next cycle.

### 8.6 Idempotency

Processing the same workout again must return the same state. No growing list of workout IDs is needed:

- While its week is current, the slot is filled, so a repeat is `duplicate`.
- At a rollover the engine sets `opened_at` to the latest start time among the workouts counted in the finished week. A repeat of any of them, or of anything earlier, is `stale`.
- After the routines are written, the server moves `opened_at` forward to the time of that write. A workout started before then used the old numbers.
- For a new program or a rollover caused by a skip, the caller supplies `opened_at`. The engine never reads a clock.

A `partial` or `off_plan` result leaves no trace in the state, so repeating it changes nothing. After an undo the server must not reprocess the undone workout unless the user asks.

> **DECISION NEEDED D21: workouts edited or deleted after they were counted.** (a) Ignore; the user can undo and recalculate by hand; (b) re-evaluate automatically. **Recommend (a)** until the available events are known (open question 6 in `HEVY-API-NOTES.md`).

## 9. Explanations

Every weight and every TM change carries one, built from the same values as the number. ASCII only, no trailing zeros. The unrounded value appears only if it differs from the result.

| Case | Format example |
| --- | --- |
| No rounding | `TM 100 kg x 85% = 85 kg` |
| Rounded | `TM 95 kg x 85% = 80.75 -> 80 kg` |
| Raised to the bar | `TM 40 kg x 40% = 16 -> 20 kg (bar)` |
| AMRAP marker | `Last set 5+ (AMRAP)` |
| TM from tested 1RM | `1RM 317 lb x 90% = 285.3 -> TM 285 lb` |
| TM from estimate | `90 kg x 5 reps: e1RM 104.985 kg x 90% = 94.4865 -> TM 94 kg` |
| Progression | `AMRAP 8 reps at 85 kg; cycle complete: TM 100 -> 102.5 kg` |
| Missed minimum | `Missed: 2 of 3 reps at 85 kg; TM 95 x 90% = 85.5 kg` |
| Held after a skip | `Week 2 skipped: TM stays 95 kg` |
| Not advanced | `2 of 3 main sets logged: week 1 not advanced` |

- The progression line quotes the AMRAP set of week 3. The missed line quotes the first miss of the cycle.
- A routine note has a header, `Cycle 2, week 1`, then one line per main set, the AMRAP marker, and one line for the supplemental weight. Warm-up lines are shown in the app only.
- Each line is at most 80 characters. The total limit of a Hevy note is unknown (open question 4). If it is too short, drop the supplemental line first, then the lines for sets 1 and 2.

## 10. Worked examples: weights

All tables use the default bar and plates, a warm-up, and nearest rounding with ties down. The BBB rows apply to each of weeks 1-3. FSL and BBB are alternatives, shown together for testing. Values separated by `/` are consecutive sets; in the FSL row they are weeks 1, 2 and 3.

### 10.1 Initial TMs

| Lift | Input | Calculation | TM |
| --- | --- | --- | --- |
| Bench, kg | 90 x 5 | 90 x 5 x 0.0333 + 90 = 104.985; x 90% = 94.4865 | 94 |
| Bench, kg | direct 95 | - | 95 |
| Squat, lb | tested 317 | 317 x 90% = 285.3 | 285 |
| Squat, lb | 275 x 5 | 275 x 5 x 0.0333 + 275 = 320.7875; x 90% = 288.70875 | 288 |

### 10.2 Bench press, TM 95 kg

| Week | Block | Sets | % of TM | Exact | Rounded |
| --- | --- | --- | --- | --- | --- |
| 1-3 | Warm-up | 5, 5, 3 | 40 / 50 / 60 | 38 / 47.5 / 57 | 37.5 / 47.5 / 57.5 |
| 1 | Main | 5, 5, 5+ | 65 / 75 / 85 | 61.75 / 71.25 / 80.75 | 62.5 / 70 / 80 |
| 2 | Main | 3, 3, 3+ | 70 / 80 / 90 | 66.5 / 76 / 85.5 | 67.5 / 75 / 85 |
| 3 | Main | 5, 3, 1+ | 75 / 85 / 95 | 71.25 / 80.75 / 90.25 | 70 / 80 / 90 |
| 4 | Deload | 5, 5, 5 | 40 / 50 / 60 | 38 / 47.5 / 57 | 37.5 / 47.5 / 57.5 |
| 1-3 | FSL | 5 x 5 | 65 / 70 / 75 | 61.75 / 66.5 / 71.25 | 62.5 / 67.5 / 70 |
| 1-3 | BBB 50 | 5 x 10 | 50 | 47.5 | 47.5 |
| 1-3 | BBB 60 | 5 x 10 | 60 | 57 | 57.5 |
| 1-3 | BBB 70 | 5 x 10 | 70 | 66.5 | 67.5 |

71.25 is halfway between 70 and 72.5; the tie goes down.

### 10.3 Squat, TM 285 lb

| Week | Block | Sets | % of TM | Exact | Rounded | Sent, kg |
| --- | --- | --- | --- | --- | --- | --- |
| 1-3 | Warm-up | 5, 5, 3 | 40 / 50 / 60 | 114 / 142.5 / 171 | 115 / 140 / 170 | 52.163 / 63.503 / 77.111 |
| 1 | Main | 5, 5, 5+ | 65 / 75 / 85 | 185.25 / 213.75 / 242.25 | 185 / 215 / 240 | 83.915 / 97.522 / 108.862 |
| 2 | Main | 3, 3, 3+ | 70 / 80 / 90 | 199.5 / 228 / 256.5 | 200 / 230 / 255 | 90.718 / 104.326 / 115.666 |
| 3 | Main | 5, 3, 1+ | 75 / 85 / 95 | 213.75 / 242.25 / 270.75 | 215 / 240 / 270 | 97.522 / 108.862 / 122.470 |
| 4 | Deload | 5, 5, 5 | 40 / 50 / 60 | 114 / 142.5 / 171 | 115 / 140 / 170 | 52.163 / 63.503 / 77.111 |
| 1-3 | FSL | 5 x 5 | 65 / 70 / 75 | 185.25 / 199.5 / 213.75 | 185 / 200 / 215 | 83.915 / 90.718 / 97.522 |
| 1-3 | BBB 50 | 5 x 10 | 50 | 142.5 | 140 | 63.503 |
| 1-3 | BBB 60 | 5 x 10 | 60 | 171 | 170 | 77.111 |
| 1-3 | BBB 70 | 5 x 10 | 70 | 199.5 | 200 | 90.718 |

142.5 is halfway between 140 and 145; the tie goes down.

## 11. Worked examples: progression

| Case | Input | New TM | Next week 1, set 1 |
| --- | --- | --- | --- |
| kg, all complete | Bench TM 95, AMRAP 8, 5, 3 reps | 95 + 2.5 = 97.5 | 63.375 -> 62.5 |
| lb, all complete | Squat TM 285, AMRAP 9, 6, 2 reps | 285 + 10 = 295 | 191.75 -> 190 |
| kg, missed | Bench TM 95, week 2: 2 of 3 reps at 85 | 95 x 90% = 85.5 | 55.575 -> 55 |
| lb, missed | Squat TM 285, week 3: 0 of 1 reps at 270 | 285 x 90% = 256.5 -> 256 | 166.4 -> 165 |
| kg, skipped | Bench TM 95, week 2 skipped, others complete | 95 | 61.75 -> 62.5 |

In the first row, set 1 stays at 62.5 kg although the TM went up. This is the effect described in section 7.3.

The two misses under the other options of D10:

| Case | (a) Re-estimate | (b) Drop 10% | (c) Repeat | (d) Back three cycles |
| --- | --- | --- | --- | --- |
| Bench 95 kg, 85 x 2 | e1RM 90.661; x 90% = 81.5949 -> 81.5 | 85.5 | 95 | 87.5 |
| Squat 285 lb, 270 x 0 | undefined at 0 reps | 256 | 285 | 255 |

## 12. Worked examples: evaluating a workout

Bench, TM 95 kg, week 1. Prescribed: 62.5 x 5, 70 x 5, 80 x 5+.

| Logged working sets (kg x reps) | Case | Matched sets | Outcome | AMRAP recorded |
| --- | --- | --- | --- | --- |
| 62.5x5, 70x5, 80x8 | as written | 1, 2, 3 | `complete` | 80x8 |
| 62.5x5, 70x5 | stopped early | none | `partial` | - |
| 62.5x5, 70x5, 80x3 | missed minimum | 1, 2, 3 | `complete_missed` | 80x3 |
| 62.5x5, 70x5, 85x1, 80x7 | extra heavy single | 1, 2, 4 | `complete` | 80x7 |
| 65x5, 70x5, 80x6, 62.5x5, 62.5x5 | first set heavier, then FSL | 1, 2, 3 | `complete` | 80x6 |
| 62.5x5, 70x5, 77.5x9 | last set too light | none | `off_plan` | - |
| 62.5x5, 70x5, 80x3, 80x5 | second attempt | 1, 2, 3 | `complete_missed` | 80x3 |
| 70x5, 80x5, 47.5x10, 47.5x10 | first set skipped, then BBB | none | `off_plan` | - |
| 62.5x5, 70x5, 82.5x6 | last set heavier | 1, 2, 3 | `complete` | 82.5x6 |

## 13. Decisions to approve

| ID | Question | Recommendation |
| --- | --- | --- |
| D1 | Day order | Press, deadlift, bench, squat |
| D2 | TM ratio | 90% default, 85% selectable |
| D3 | 1RM estimate | 1 rep counts as tested; 2-10 reps accepted |
| D4 | TM grid | Down to 0.5 kg / 1 lb |
| D5 | Deload placement | Every 4th week |
| D6 | Warm-up sets | Preference, on by default |
| D7 | Supplemental defaults | None; BBB 50% without a ramp; FSL 5 x 5 |
| D8 | Supplemental in deload | None |
| D9 | Metric increments | +2.5 / +5 kg |
| D10 | Missed minimum reps | Drop the TM by 10% |
| D11 | When the drop applies | End of the cycle |
| D12 | Plate model | Denominations without counts |
| D13 | Rounding mode | Nearest, ties down |
| D14 | `weight_kg` precision | 3 decimals |
| D15 | What moves the program | The whole week, all four lifts together |
| D16 | Workout not from a Ninety routine | Ignored; user can count it manually |
| D17 | Session with missed reps | Advances, recorded as a miss |
| D18 | Lighter than prescribed | Does not advance; user can override |
| D19 | Supplemental required | No |
| D20 | Skipped day | Explicit action; that lift's TM is held |
| D21 | Workout edited after counting | Ignored; user can undo |

## 14. Out of scope

- 5's PRO, leader/anchor blocks, 7th-week protocol, TM test week.
- Joker sets, Second Set Last, Boring But Strong, Widowmakers, BBB with the opposite lift, an automatic BBB ramp.
- Assistance exercises, conditioning, rest times.
- Two- and three-day schedules, more than four lifts, two main lifts in one session.
- Autoregulation by RPE, and changing the TM from AMRAP results.
- Different bars per lift, plate counts, minimum bar height for deadlifts.

## 15. Sources

No book or article was opened in full: direct access to jimwendler.com, t-nation.com, elitefts.com and thefitness.wiki was blocked. **[S]** means the statement appeared in excerpts returned by a web search on 23 December 2026, mostly from secondary sites. The owner should check the points below against his copies of *5/3/1* (2nd edition) and *5/3/1 Forever*.

| Statement | Where the excerpt came from |
| --- | --- |
| TM of 90%, or 85% | Wendler, "5/3/1 for Hardgainers" (85%), jimwendler.com; [5/3/1 Primer](https://thefitness.wiki/5-3-1-primer/) (both) |
| +5 lb upper, +10 lb lower | T Nation forum; "5/3/1 for Hardgainers" (5 or 10 lb) |
| +2.5 / +5 kg | [Men's Health UK](https://www.menshealth.co.uk/uk/building-muscle/a45033612/5-3-1-method-explained/) |
| e1RM formula | A calculator or guide site; the excerpt did not say which |
| Warm-up 40/50/60% x 5, 5, 3 | [Lift Vault calculator](https://liftvault.com/resources/531-calculator/) |
| Deload 40/50/60% x 5; every 4th week, later about every 7th | [Lift Vault, deload week](https://www.liftvault.com/training/deload-week) |
| BBB 50-60% of TM; lighter or 3 x 10 in the deload | Wendler, ["Boring But Big"](https://www.jimwendler.com/blogs/jimwendler-com/101077382-boring-but-big) |
| BBB ramp 50/60/70% | [Gigas Nutrition](https://gigasnutrition.com/en/blogs/training/5-3-1-boring-but-big) |
| FSL 5 x 5 at 65/70/75% | Lift Vault calculator; 5/3/1 Primer |
| Press, deadlift, bench, squat | Wendler's BBB template as quoted in search results; [Boostcamp](https://boostcamp.app/jim-wendler/5-3-1-boring-but-big) |
| Going back three cycles after a stall | T Nation forum post, not Wendler |
| No TM increase after substandard reps | Search summary of jimwendler.com and T Nation results; exact page not identified |

**Not verified, please check in the books:**

1. The percentages and reps of weeks 1-3 in section 4. They come from the task brief and match the well-known scheme; the excerpts confirmed only the first set of each week, through FSL.
2. What the 2nd edition prescribes after missed reps (D10). No excerpt gave Wendler's own rule for a reset. One, attributed to him, says the TM is not increased when reps fall short of his standards, which supports option (c).
3. Whether the books give a rounding rule (D13).
4. FSL as a single AMRAP set, and its rep target.
5. That AMRAP results never change the TM (section 6.3).

Hevy API facts come from `docs/HEVY-API-NOTES.md`. The set types used in section 8.3 (warm-up, drop set) and whether 0 reps can be logged are not covered there and must be checked against the current API.
