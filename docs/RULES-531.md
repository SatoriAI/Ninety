# 5/3/1 rules

Status: draft, awaiting owner approval. This document is the only specification of 5/3/1 that `engine/` implements. If the code and this document disagree, the code is wrong.

D15 is decided. Items marked **DECISION NEEDED** (the rest of D1-D21) are choices where sources differ or where the program does not say. The text around each one is written as if the recommendation were accepted, and the worked examples use the recommendations. Section 13 lists them all.

Provenance tags, explained in section 15: **[S]** seen in search excerpts of a source, **[C]** well-known convention not re-verified, **[N]** Ninety's own rule.

## 1. Terms and number handling

| Term | Meaning |
| --- | --- |
| TM | Training max. Held per lift, in the user's unit. Every percentage is a percentage of the TM, never of the 1RM. |
| e1RM | Estimated one-rep max |
| Main sets | The three percentage sets of the day |
| AMRAP, `+` | As many reps as possible, with a prescribed minimum. `5+` means at least 5. |
| Supplemental | BBB or FSL sets after the main sets |
| Position | The cycle and week a lift is in. Each lift has its own (section 8.1). |
| Week | One of the four sessions of a cycle, for one lift. Not a calendar week. |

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

> **DECISION NEEDED D1: default day order.** (a) Press, deadlift, bench, squat, the order in Wendler's published templates [S]; (b) squat, bench, deadlift, press, common in spreadsheets [C]. **Recommend (a).** The order only sets routine names and breaks ties when the next session is suggested; no weight depends on it.

- Ninety creates exactly four routines, one per day, and rewrites them in place. A free Hevy account allows four routines, so no feature may need a fifth. [N]
- A routine holds one entry of the main lift with, in order: warm-up sets (if enabled, type `warmup`), the three main sets and any supplemental sets (type `normal`).
- Each routine holds its lift's current session only. The four routines may therefore show different weeks.

## 3. Training max

### 3.1 Initial value

The user picks one method per lift:

| Method | Input | TM |
| --- | --- | --- |
| Tested 1RM | weight | `floor_tm(1RM x ratio)` |
| Estimated 1RM | weight, reps | `floor_tm(e1RM x ratio)` |
| Direct | TM | as entered: greater than 0, at most 2 decimal places, no rounding |

`e1RM = weight x reps x 0.0333 + weight` [S]. The constant is exactly `0.0333`, not 1/30. The e1RM itself is not rounded.

- A 1RM weight is greater than 0. It and a directly entered TM have at most 2 decimal places, judged by value: trailing zeros do not count, so `95.000` is accepted as 95.
- Reps for an estimate are a whole number, 1 or more, up to the limit in D3.
- A TM that would be 0 after `floor_tm` is refused.

> **DECISION NEEDED D2: ratio of TM to 1RM.** (a) 90%, the original program [S]; (b) 85%, used in Wendler's later writing [S]. **Recommend (a) as the default with (b) selectable.** One ratio applies to all four lifts.

> **DECISION NEEDED D3: limits of the estimate.** The formula gives 103.33% of the weight for a single rep, and gets less reliable as reps rise. (a) Apply it to any rep count; (b) treat 1 rep as a tested 1RM (`e1RM = weight`), accept 2-10 reps, reject more than 10. **Recommend (b).**

### 3.2 Rounding of the training max

`floor_tm(x)` is the largest multiple of the TM grid that is not above `x`. The grid is **0.5 kg** or **1 lb** and does not depend on plates.

> **DECISION NEEDED D4: TM grid.** (a) Keep the exact product, such as 94.4865 kg; (b) round down to 0.5 kg / 1 lb; (c) round down to 2.5 kg / 5 lb. **Recommend (b).** It is readable in a note and costs less than 0.5 kg / 1 lb. (c) can take several percent off a light press.

`floor_tm` applies to: a TM derived from a 1RM, a reset (section 6.2), and a change of unit. It does not apply to a direct entry or to the increment at the end of a cycle.

**Changing unit** converts each TM with the factor in section 7.4, applies `floor_tm` in the new unit (to pounds: the largest whole `n` with `n x 0.45359237 <= TM in kg`, so no division is needed), and needs the user's acceptance because it changes routines. Bar and plates are chosen again, not converted. Each lift keeps its cycle and week. A change of unit that would give any TM of 0 is refused. Under D4 option (a), which has no grid, a change of unit still floors to the default grid of the new unit (0.5 kg or 1 lb), because a kilogram value has no exact decimal in pounds.

## 4. The cycle

Each lift goes through these weeks on its own.

| Week | Set 1 | Set 2 | Set 3 |
| --- | --- | --- | --- |
| 1 | 65% x 5 | 75% x 5 | 85% x 5+ |
| 2 | 70% x 3 | 80% x 3 | 90% x 3+ |
| 3 | 75% x 5 | 85% x 3 | 95% x 1+ |
| 4 (deload) | 40% x 5 | 50% x 5 | 60% x 5 |

- Set 3 in weeks 1-3 is the AMRAP set. The deload week has none. [S]
- Hevy has no AMRAP set type. The set is written as `normal` with the minimum as the rep target (5, 3 or 1), and the pinned note marks it as AMRAP. The note marks every AMRAP set of the plan, main or supplemental (section 9.3). Whether `rep_range` can also show "5 or more" is a question to test.
- The result of an AMRAP set is shown to the user. It never changes a weight within the cycle (section 6.3).

> **DECISION NEEDED D5: deload placement, counted per lift.** (a) Every 4th week, the original program [S]; (b) every 7th week: two three-week cycles, then a deload or a TM test, as in the later leader/anchor structure [S]. **Recommend (a).** (b) also needs 5's PRO weeks, a TM test week and a choice of leader and anchor templates, so it is a different program definition rather than a setting. With either, lifts that have drifted apart deload in different calendar weeks, so there may be no fully light week. A user who wants one can realign lifts with a skip (D20).

## 5. Warm-up and supplemental work

### 5.1 Warm-up

40% x 5, 50% x 5, 60% x 3 of TM [S], written as Hevy warm-up sets, weeks 1-3 only. In the deload week the main sets already are these percentages, so no warm-up is generated.

> **DECISION NEEDED D6: warm-up sets.** (a) Always; (b) never; (c) a preference, on by default; (d) a preference, off by default. **Recommend (c).** Warm-up sets never affect advancement.

### 5.2 Supplemental variants

One variant is active for all four lifts and can be changed at any time (section 8.4). The supplemental lift is always the day's main lift, so its weight depends only on that lift's TM and week. This is also why the opposite-lift form of BBB is out of scope: a routine would then depend on two lifts in possibly different weeks.

| Variant | Sets | Weight |
| --- | --- | --- |
| `none` | - | - |
| `bbb_50`, `bbb_60`, `bbb_70` | 5 x 10 | 50%, 60% or 70% of TM, the same in weeks 1-3. Three variants, so that a variant is one value from a closed set and carries no parameter |
| `fsl` | 5 x 5 | Percentage of main set 1 that week: 65%, 70%, 75% |
| `fsl_amrap` | 1 x 5+ | Same as `fsl` |

> **DECISION NEEDED D7: supplemental defaults.** Sources give 50-60% as the general BBB range and 50/60/70 as a month-by-month ramp [S]. **Recommend:** variant `none` by default; `bbb_50` as the suggested BBB variant, with `bbb_60` and `bbb_70` selectable and **no automatic ramp**; FSL as 5 x 5, with one AMRAP set selectable and a rep target of 5 in every week. An FSL AMRAP result is never used by any rule.

> **DECISION NEEDED D8: supplemental work in the deload week.** (a) None; (b) BBB reduced to 3 x 10 or a lighter load, which Wendler's BBB article suggests [S]; (c) unchanged. **Recommend (a).** It is the only option that fits every variant without inventing a percentage.

## 6. Training max progression

Apart from a manual change (section 6.4), a lift's TM changes at one point: **when that lift leaves week 4**, by a finished or skipped deload, and enters week 1 of its next cycle. The deload still uses the old TM. The other lifts are not affected. Each lift is judged on its own results from weeks 1-3; the deload itself has no influence.

| The lift's results in weeks 1-3 (first match wins) | New TM |
| --- | --- |
| At least one `complete_missed` | Reset, section 6.2 |
| At least one `skipped` | Unchanged |
| All three `complete` | `TM + increment` |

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
> | (a) Re-estimate | `floor_tm(e1RM of the missed AMRAP set x ratio)`, never above the current TM | A common reading of the book [C]. At a 90% ratio it cuts about 13% or more. Undefined in the cases below, where (b) applies instead. |
> | (b) Drop 10% | `floor_tm(TM x 90%)` | Always defined, one step by hand |
> | (c) Repeat | unchanged | One excerpt attributed to Wendler says the TM is not increased after a cycle with substandard reps [S]. A TM that is too high stays too high. |
> | (d) Go back three cycles | `TM - 3 x increment` | Described on forums as the recommended reset [S, forum only] |
>
> If (a) is chosen, it uses the first missed week of the cycle. It is undefined, and falls back to (b), when the AMRAP set has 0 reps, when set 1 or 2 was missed, and when the week was counted by hand.
>
> **Recommend (b).** It has no special cases and gives a cut between (a) and (c). Several misses of one lift in one cycle cause one drop, and only for that lift. The user may set a different TM by hand at any time.

A drop or a re-estimate that would floor to 0 leaves the TM unchanged, and the TM's line says so (section 9.2).

> **DECISION NEEDED D11: when the drop applies.** (a) When the lift leaves week 4 of that cycle, like the increment; (b) at once, recalculating the lift's remaining weeks. **Recommend (a).** One lift then has one moment per cycle when its TM can change. The app may suggest a manual TM change after a miss, but the engine does not make one.

### 6.3 AMRAP performance

Reps above the minimum do not change the TM, neither mid-cycle nor at the end of the cycle. The increment is fixed. [S for the fixed increment, C for the rest]

### 6.4 Manual change

A manual TM change affects one lift. It takes effect in the lift's current week and plans only that lift's routine again; cycle and week are kept. At the end of the cycle the table above applies to the new TM. Earlier `complete_missed` results of that lift in that cycle become `complete` without logged sets, like a week counted by hand, so that one miss is not corrected twice. [N]

## 7. Rounding and units

### 7.1 Loadable weights

Inputs are one bar weight `B`, used for all four lifts, and a list of plate denominations. A weight is loadable if it equals `B` plus twice the sum of any plates from the list, with repetition allowed.

- The bar and every plate weigh more than 0 and have at most 2 decimal places, in either unit.
- There are at most 12 plate sizes, and a plate weighs at most 100 in either unit. Together with the 2 decimal places this bounds the work of finding a loadable weight.
- A plate with a counted number of pairs is refused until option (b) of D12 is specified.

When every denomination is a multiple of the smallest one, `p`, this is simply `B + k x step`, where `step = 2 x p` and `k = 0, 1, 2, ...`. This holds for both default sets:

| Unit | Bar | Plates | Step |
| --- | --- | --- | --- |
| kg | 20 | 25, 20, 15, 10, 5, 2.5, 1.25 | 2.5 |
| lb | 45 | 45, 35, 25, 10, 5, 2.5 | 5 |

**Invariant:** when every plate is a multiple of the smallest plate `p`, every weight `W` satisfies `W >= B`, and `W - B` is a whole multiple of `2 x p`. `W` itself need not be a multiple of anything: with a 44 lb bar the weights are 44, 49, 54 and so on. For other plate sets, such as 1.25 and 0.5 kg, the invariant is membership in the loadable set defined above.

> **DECISION NEEDED D12: plate model.** (a) A list of denominations, each treated as unlimited; (b) denominations with the number of pairs owned. **Recommend (a).** Few people know the plate counts of a commercial gym. The cost is that a sparse home gym can be given a weight it cannot load.

### 7.2 Rounding mode

> **DECISION NEEDED D13: rounding mode.** No rule by Wendler was found. (a) Nearest, ties up; (b) nearest, ties down; (c) always down. **Recommend (b).** It stays closest to the percentages and resolves ties toward the lighter weight, in line with a program that starts light. (c) lowers the average load by about half a step.

`round_load(x)` picks from the loadable weights of section 7.1:

| Option | Mode | Result |
| --- | --- | --- |
| (a) | `nearest_ties_up` | The closest weight to `x`; if two are equally close, the higher one |
| (b) | `nearest_ties_down` | The closest weight to `x`; if two are equally close, the lower one |
| (c) | `down` | The heaviest weight not above `x` |

In every mode, if `x` is below the bar, the result is the bar.

### 7.3 Consequences

- A higher TM never gives a lower weight.
- A small increment can leave some sets unchanged from one cycle to the next. For example, 65% of 2.5 kg is 1.625 kg, less than a 2.5 kg step. This is expected.
- For a very light TM several sets can all equal the bar.

### 7.4 Kilograms sent to Hevy

Hevy stores `weight_kg` only. For a pound user the weight is calculated **and rounded in pounds**, and only then converted: `weight_kg = weight_lb x 0.45359237`. The result is quantized half up to 3 decimals (D14). It is not rounded to kilogram plates. For a kilogram user the rounded weight is sent with the decimals it has, which are at most 2 because of the limits in section 7.1.

> **DECISION NEEDED D14: precision of `weight_kg`.** 135 lb is exactly 61.23496995 kg. (a) 2 decimals: 61.23, which is 134.98904 lb and can show as 134.99; (b) 3 decimals: 61.235, which is 135.00007 lb and shows as 135 at up to 2 decimals. **Recommend (b).** With 3 decimals every multiple of 0.5 lb up to 1000 lb returns to itself at 2 decimals; with 2 decimals more than half do not.

**Question to test on the deployment:** does Hevy keep 3 decimals, and what does the app show for 135 lb, 185 lb and 270 lb? If Hevy truncates to 2 decimals, the display error cannot be fixed by us, and the note, which states pounds, is the reference.

### 7.5 Logged weights shown to the user

Logged weights arrive in kilograms and are stored and compared in kilograms (section 8.3). They are converted only when quoted in a text:

- **Pound user:** the multiple of 0.5 lb closest to `weight_kg / 0.45359237`, the lower one on a tie. Example: 122.47 kg is 270.0001 lb and is shown as `270 lb`.
- **Kilogram user:** the multiple of 0.01 kg closest to `weight_kg`, the lower one on a tie.

Half a pound is the finest step section 7.4 is checked for, and it equals the loading step of 0.25 lb plates. Every such weight sent with 3 decimals, or returned with only 2, is quoted as the original number.

## 8. Advancement

> **D15: what moves the program forward. DECIDED 2026-12-23: per lift.** Each lift has its own position. A finished session moves only its own lift and rewrites only that lift's routine. A whole-week mode, where all four lifts move together, is out of scope for now.

### 8.1 State

The program state is held **per lift**, with nothing shared between lifts. Unit, bar, plates, rounding, TM ratio, warm-up and supplemental variant are user preferences. The caller passes them to the engine separately, and they are not part of the state.

| Field | Meaning |
| --- | --- |
| TM | Current training max, together with the explanation of its last change (section 9.2) |
| Cycle, week | The lift's position: the session it has to do next. Cycle counts from 1, week is 1-4. |
| Results | For each week from 1 to 3 already left in this cycle: the outcome (`complete`, `complete_missed` or `skipped`), the AMRAP set as logged, and the first missed set as logged with its prescribed reps. A week counted by hand has an outcome only. |
| First-stage TM | The TM the lift last held in the first stage of its program. In the first stage it equals the TM and changes with it. 5/3/1 has only one stage, so here the two are always equal; the field exists for programs with several stages. |
| `opened_at` | Start of the period in which a workout can count for this position (section 8.6) |

**Lifts may be in different weeks, and in different cycles.** This is normal: after Monday's press session the press is in week 2 while the other three are in week 1. It also happens when a day is missed, and then lasts until the user catches up. No lift waits for another, and no rule reads another lift's position.

What the user is shown:

- Each lift with its own cycle and week, for example `Bench press: cycle 1, week 2`. Its routine always holds that session.
- Where one "current week" is needed, it is the position of the lift that is furthest behind (lowest cycle, then lowest week), with the number of lifts ahead of it: `Cycle 1, week 1: 3 of 4 lifts done`. It is for display only.
- The "next session" is the lift that is furthest behind; ties go to the lowest day number in section 2. The user may train any lift instead.

### 8.2 Which workouts are considered

A workout can move at most one lift: the one whose routine its `routine_id` names. Checks run in this order. The first that applies ends processing with the state unchanged and `advanced = False`:

1. `routine_id` is null or is not one of the four Ninety routines: `not_ninety`.
2. The workout started at or before that lift's `opened_at`: `stale`.
3. Section 8.3 gives `partial` or `off_plan`.

> **DECISION NEEDED D16: workouts not started from a Ninety routine.** (a) Ignore, with a manual "count this workout" action; (b) match any workout to a lift by exercise. **Recommend (a).** Hevy workouts carry a nullable `routine_id`, so the link is exact and no guessing is needed. With (b), a casual bench session could advance the bench. Manual counting also covers a missing link.

Other exercises in the workout are ignored, including the other three main lifts. If the main lift was swapped for another exercise, its sets are absent and the result is `partial`.

### 8.3 Evaluating the main sets

Compare against the plan Ninety last wrote for this lift, as stored by Ninety and not as read back from Hevy, because Hevy may update a routine after a workout. Compare in kilograms, with a tolerance of 0.1 kg to absorb unit conversion.

1. **Candidates:** sets of the main lift with type `normal` or `failure`, in workout order, across all entries of that exercise. Leave out types `warmup` and `dropset`, and sets with no weight or no rep value. A recorded 0 reps stays in and counts as a failed attempt.
2. Fewer than three candidates: `partial`.
3. **Match:** choose three candidates in workout order, one for each main set, each weighing at least its prescribed weight minus the tolerance. If several choices exist, take the one with the most weights equal to the prescription (within the tolerance). If still tied, take the earliest: compare the position of the first set, then the second, then the third.
4. No such choice exists: `off_plan`.
5. All three have at least the prescribed reps: `complete`. Otherwise: `complete_missed`.
6. The AMRAP result is the weight and reps of the third matched set, as logged.

In the deload week step 5 always gives `complete`.

Extra sets and heavier weights are accepted, the first attempt at a weight counts, and missing warm-up or supplemental sets have no effect. Section 12 has examples.

> **DECISION NEEDED D17: does a session with missed reps advance its lift?** (a) Yes, recorded as a miss that affects that lift's TM at the end of its cycle; (b) no, the lift repeats the session. **Recommend (a).** All the work was attempted. Under (b) a TM that is too high would hold the lift in the same week, and the rule in section 6.2 would never run.

> **DECISION NEEDED D18: main sets lighter than prescribed.** (a) Does not advance; the user may repeat the session or choose "count it anyway"; (b) advances as a miss; (c) advances normally. **Recommend (a).** The engine cannot tell a typing error from a deliberate light day, and waiting costs little because only this lift is held. Under (b), `off_plan` in weeks 1-3 is stored as `complete_missed` with no logged sets, like a week counted by hand, and the TM's line says so (section 9.2); in the deload week it is `complete`.

> **DECISION NEEDED D19: is supplemental work required?** (a) No; (b) yes. **Recommend (a).** Progression depends only on the main sets.

**"Count it anyway"** is available for `partial`, `off_plan` and `not_ninety`. The user chooses the lift, if there is no link, and `complete` or `complete_missed`. The week is then **counted by hand**: no logged set is stored or quoted, even if the workout has some, because the sets did not match the plan or were never checked against it. It is a user action and is logged.

### 8.4 Moving a lift

- `complete`, `complete_missed` or a skip moves the lift: week 1 to 2, 2 to 3, 3 to 4. Leaving week 4 runs progression for this lift (section 6), which stores the new TM with its explanation, then adds one to the cycle, clears the results and opens week 1. The explanation belongs to the TM, so clearing the results does not remove it.
- Only this lift's routine is planned again. The other three routines, positions and TMs do not change.
- Lifts may be trained in any order. There is no calendar: a week can take any number of days.
- If a write needs the user's acceptance, the lift moves when the proposal is accepted. Until then its position and routine stay as they are, and further workouts for that lift are ignored. Other lifts are not affected. If the proposal is rejected, the lift stays where it is.
- A change of a preference that affects the plan rewrites all four routines, each for its lift's current week, and takes effect together with that write. It changes no position. Only a change of unit also changes the TMs (section 3.2).

### 8.5 Missed and skipped days

A **missed** day needs no action. The lift stays in its week and its routine stays ready; the other lifts carry on. A missed day never changes a TM. A **skip** is an explicit user action that moves one lift to its next week without a workout, to realign it with the others or to leave out a deload.

> **DECISION NEEDED D20: effect of a skip.** (a) If a week from 1 to 3 was skipped, that lift's TM stays unchanged at the end of its cycle, while a skipped week 4 has no effect; (b) the TM still goes up; (c) no skip action, a lift moves only by training. **Recommend (a).** With per-lift positions nothing is blocked without a skip, so (c) is workable, but lifts could then be realigned only by extra sessions.

### 8.6 Idempotency

Processing the same workout again must return the same state. One timestamp per lift is enough:

- When a workout moves a lift, the engine sets that lift's `opened_at` to the workout's start time, unless it is already later. A repeat of that workout, or of any earlier one for the lift, is `stale`.
- After the routine is written, the server moves `opened_at` forward to the time of the write. A workout started before then used the old numbers.
- For a new program or a skip, the caller supplies `opened_at`. The engine never reads a clock.

A `partial` or `off_plan` result leaves no trace in the state, so repeating it changes nothing. After an undo or a rejected proposal, the server must not process that workout again unless the user asks. An undo restores one lift.

> **DECISION NEEDED D21: workouts edited or deleted after they were counted.** (a) Ignore; the user can undo and recalculate by hand; (b) poll the Hevy events list and re-evaluate. **Recommend (a).** Hevy sends no webhook for edits or deletions. Under (b), a changed result would also have to be carried through every later week of that lift, some of it already trained.

### 8.7 Rules for the options and the edges

These complete sections 6 and 8 where an option other than the recommended one, or an edge, needs a rule.

- **D10 (a), section 6.2.** The estimate is made from the logged weight as it is quoted (section 7.5), in the user's unit, within the limits of D3: one rep is a tested 1RM where the program says so, and more reps than an estimate accepts fall back to (b). An estimate above the current TM leaves the TM unchanged, and the line says so. The line of (a) can pass 80 characters; the option is not offered until it has a shorter form.
- **D10 (d), section 6.2.** A result of 0 or less leaves the TM unchanged, and the line says so.
- **D11 (b), section 6.2.** The change is made when the lift leaves the first missed week of its cycle, and only then. When the lift leaves the last week, the TM and its line stay as they are, and a change of stage happens there.
- **First-stage TM, section 8.1.** A TM changed as the lift leaves the first stage was never held there: the first-stage TM keeps the earlier value, under D11 (a) and (b) alike.
- **Held reasons, section 8.2.** Only `partial` carries a line (section 9.1), and only when fewer sets than main sets were logged. `not_ninety`, `stale`, `off_plan` and `missed_reps` carry none.
- **Pound users, section 8.3.** The prescribed weight is the planned pounds x 0.45359237, exact, not the 3-decimal value sent to Hevy (section 7.4). The two differ by at most 0.0005 kg.
- **D17 (b), section 8.3.** The reason is `missed_reps`. With D18 (b), sets that are too light are held as `missed_reps` too: a miss repeats the session.
- **D18 (c), section 8.3.** The week is stored as `complete` with no logged sets, whatever the reps, because no set was matched.
- **D19 (b), section 8.3.** The supplemental sets of the plan must follow the last matched main set, in order, each at least its prescribed weight minus the tolerance. Their reps are not judged. Otherwise the result is `partial`, without a line.
- **Count it anyway, section 8.3.** In the deload week the week is `complete` whichever outcome was chosen. A workout that started at or before the lift's `opened_at` is `stale` and cannot be counted by hand; counting one moves `opened_at` to its start, so it cannot be counted twice.
- **Skip, section 8.6.** A skip never moves `opened_at` back: when the time supplied is earlier, `opened_at` stays. A skip is not idempotent in the engine; the server applies one skip once.
- **Manual change, section 6.4.** A value entered directly has the limits of a direct entry (section 3.1) and is not rounded. A TM from a 1RM or a rep set follows section 3.1 and keeps its 1RM line. Entering the value already in force is a manual change like any other: earlier misses are answered and the line reads `Manual change: TM 95 -> 95 kg`. Skipped weeks stay skipped. In the first stage the first-stage TM follows the new value; in a later stage it is kept. Under D11 (b) a miss after the manual change is the first of its cycle again and changes the new TM at once.
- **Change of unit, section 3.2.** Results are kept: a miss stored before the change still acts at the end of the cycle, on the converted TM, and its line quotes the set in the new unit. Increments are not converted; each unit has its own (section 6.1). In the first stage the first-stage TM is the converted TM; in a later stage it is converted on its own with the same grid, and one that would be 0 refuses the change. A program with a grid floors to its own. A change to the unit already in use is refused. A change there and back is never heavier and loses less than 0.5 kg + 1 lb; on the default grids it always loses 0.5 kg, or 1 or 2 lb.
- **`opened_at` after a change, section 8.6.** A manual change and a change of unit do not move `opened_at` in the engine. The server moves `opened_at` twice, for every lift whose routine a change plans anew: to the time the change is accepted, and again to the time its routine is written to Hevy. So a workout that started before the acceptance, or between the acceptance and the write, was done on the old numbers and is `stale`. A lift whose routine a change does not plan keeps its `opened_at`. Before it applies such a change, the server judges the workouts that are waiting.
- **`opened_at` after an undo, section 8.6.** An undo is a change: it opens anew every lift whose routine it writes back, at the time of the undo and again when the routine is written, so a workout done on the undone plan is `stale`. One workout is the exception: the workout whose change was undone. When the user asks for it to be judged again, it is judged with the `opened_at` its lift had before the undone change, as long as that lift still stands where it stood before that change (the same cycle, week and training max). The same holds for counting it by hand again, when it was a count by hand that was undone. Once the lift has moved, the workout is `stale` like any other. Nothing judges an undone workout again unless the user asks.
- **Long lines, section 9.3.** A TM line made by a manual change or a change of unit is refused when it is longer than 80 characters, in any week.

## 9. Explanations

### 9.1 Weights and results

Every weight and every TM change carries one, built from the same values as the number. ASCII only, no trailing zeros. The unrounded value appears only if it differs from the result.

| Case | Format example |
| --- | --- |
| No rounding | `TM 100 kg x 85% = 85 kg` |
| Rounded | `TM 95 kg x 85% = 80.75 -> 80 kg` |
| Raised to the bar | `TM 40 kg x 40% = 16 -> 20 kg (bar)` |
| AMRAP marker of the main sets | `Last main set 5+ (AMRAP)` |
| Supplemental sets | `Then 5 x 10: TM 95 kg x 50% = 47.5 kg` |
| Supplemental AMRAP set | `Then 1 x 5+ (AMRAP): TM 95 kg x 65% = 61.75 -> 62.5 kg` |
| Not advanced | `2 of 3 main sets logged: bench press stays in week 1` |

`(bar)` is written when the exact weight is below the bar, and only then: `TM 42 kg x 50% = 21 -> 20 kg` and `TM 50 kg x 40% = 20 kg` carry none.

### 9.2 Training max

The TM carries one line that says how it got its current value. It is written when the TM is set or changed, replaces the previous line, and does not change until the next change.

| Case | Format example |
| --- | --- |
| Entered directly | `TM 95 kg, entered directly` |
| Tested 1RM, or an estimate from 1 rep | `1RM 317 lb x 90% = 285.3 -> TM 285 lb` |
| 1RM product already on the grid | `1RM 100 kg x 90% = TM 90 kg` |
| Estimated 1RM | `90 kg x 5 reps: e1RM 104.985 kg x 90% = 94.4865 -> TM 94 kg` |
| Manual change to a given TM | `Manual change: TM 95 -> 90 kg` |
| Manual change from a new 1RM or rep set | The matching 1RM line above |
| Change of unit | `Unit change: TM 95 kg = 209.43 -> 209 lb` |
| Change of unit, nothing cut off | `Unit change: TM 94.805 kg = 209 lb` |
| Progression | `AMRAP 3 reps at 95 kg; cycle complete: TM 100 -> 102.5 kg` |
| Progression, week 3 counted by hand | `Cycle complete: TM 100 -> 102.5 kg` |
| Missed minimum | `Missed: 2 of 3 reps at 85 kg; TM 95 x 90% = 85.5 kg` |
| Missed minimum, week counted by hand | `Missed in week 2 (counted by hand); TM 95 x 90% = 85.5 kg` |
| Missed minimum, D18 option (b) in force, no sets stored | `Missed in week 2 (too light or by hand); TM 95 x 90% = 85.5 kg` |
| Drop would floor to 0 | `Missed: 2 of 3 reps at 20 kg; TM 0.5 x 90% = 0.45 -> 0: TM stays 0.5 kg` |
| Re-estimate would floor to 0 | `Missed: 2 of 3 reps at 0.5 kg; re-estimate -> 0: TM stays 0.5 kg` |
| Held after a skip | `Week 2 skipped: TM stays 95 kg` |

- The progression line quotes the AMRAP set of week 3. The missed line quotes the first missed set of the first missed week. The skip line names the first skipped week.
- Weights in these lines are logged weights where a set is quoted (section 7.5) and are otherwise exact. In the unit line the converted value is cut, not rounded, to 2 decimals, so it never looks higher than it is.
- The unrounded value is left out when it equals the result. In the unit line the value cut to 2 decimals is compared.
- An estimate from one rep, where the program does not treat one rep as a tested 1RM (D3 option a), reads `x 1 reps`: `100 kg x 1 reps: e1RM 103.33 kg x 90% = 92.997 -> TM 92.5 kg`.
- Under D18 option (b) the state does not tell a week missed by weight from one counted by hand, so one wording covers both.
- A TM that stays the same after a skip still gets the new line.

Lines for the options and the edges of section 8.7:

- D10 (a): `Missed: 2 of 3 reps at 85 kg; e1RM 90.661 x 90% = 81.5949 -> TM 81.5 kg`
- D10 (a), one rep as a tested 1RM: `Missed: 1 of 3 reps at 85 kg; 1RM 85 x 90% = TM 76.5 kg`
- D10 (a), estimate above the TM: `Missed: 4 of 5 reps at 100 kg; re-estimate -> 101.5: TM stays 95 kg`
- D10 (c): `Missed: 2 of 3 reps at 85 kg; TM stays 95 kg`
- D10 (d): `Missed: 2 of 3 reps at 85 kg; TM 95 - 3 x 2.5 = 87.5 kg`
- D10 (d), 0 or less: `Missed: 2 of 3 reps at 20 kg; TM 5 - 3 x 2.5 -> 0: TM stays 5 kg`
- D20 (b): `Week 2 skipped: TM 95 -> 97.5 kg`
- `FromFirstStage`: `Missed: 5 of 6 reps at 70 kg; first-stage TM 62.5 + 3 x 2.5 = 70 kg`
- A drop that is cut to the grid: `Missed: 0 of 1 reps at 270 lb; TM 285 x 90% = 256.5 -> 256 lb`

One rep reads `1 reps` in every line: `AMRAP 1 reps at 57.5 kg`. The progression line quotes the AMRAP set of the last judged week; where that week stored none, it starts `Cycle complete:`. In the not-advanced line of section 9.1 the lift is the track's name in lower case.

### 9.3 The note in Hevy

- The text goes into `pinned_notes` on the routine's exercise, as one note. Sets have no notes in Hevy, and the old `notes` field is deprecated.
- The note has these lines, in this order:
  1. A header with the lift's own position, `Cycle 2, week 1`.
  2. In week 1 of every cycle, including the first, the TM's own line (section 9.2).
  3. One line per main set, in the order the sets are trained.
  4. The marker `Last main set 5+ (AMRAP)`, when the last main set is an AMRAP set. The wording is the same whether or not other sets follow.
  5. One line per supplemental prescription of the chosen variant: `Then`, the number of sets, `x`, the reps, `+ (AMRAP)` when the reps are a minimum, a colon, and the weight line exactly as the set itself carries it.
- A deload week has no marker and no `Then` line.
- In weeks 2-4 the TM's line is shown in the app only, also when the TM was changed by hand in the middle of a cycle (section 6.4). Warm-up lines are always shown in the app only.
- 5/3/1 has no AMRAP main set other than the last, so every AMRAP set of a plan is marked (section 4). The engine writes no marker for an AMRAP main set that is not the last one; a program that has such a set needs a rule for it in its own rules document before it is published.
- Each line is at most 80 characters, for reading on a phone. A line is never cut or dropped: a plan whose note would need a longer line is refused.
- Writing `pinned_notes` replaces every pinned note on that exercise in the routine, including one the user added there.

Complete notes for the bench press at TM 95 kg, entered directly, in cycle 1:

`none`, week 1:

```
Cycle 1, week 1
TM 95 kg, entered directly
TM 95 kg x 65% = 61.75 -> 62.5 kg
TM 95 kg x 75% = 71.25 -> 70 kg
TM 95 kg x 85% = 80.75 -> 80 kg
Last main set 5+ (AMRAP)
```

`bbb_50`, week 1:

```
Cycle 1, week 1
TM 95 kg, entered directly
TM 95 kg x 65% = 61.75 -> 62.5 kg
TM 95 kg x 75% = 71.25 -> 70 kg
TM 95 kg x 85% = 80.75 -> 80 kg
Last main set 5+ (AMRAP)
Then 5 x 10: TM 95 kg x 50% = 47.5 kg
```

`bbb_60`, week 1:

```
Cycle 1, week 1
TM 95 kg, entered directly
TM 95 kg x 65% = 61.75 -> 62.5 kg
TM 95 kg x 75% = 71.25 -> 70 kg
TM 95 kg x 85% = 80.75 -> 80 kg
Last main set 5+ (AMRAP)
Then 5 x 10: TM 95 kg x 60% = 57 -> 57.5 kg
```

`bbb_70`, week 1:

```
Cycle 1, week 1
TM 95 kg, entered directly
TM 95 kg x 65% = 61.75 -> 62.5 kg
TM 95 kg x 75% = 71.25 -> 70 kg
TM 95 kg x 85% = 80.75 -> 80 kg
Last main set 5+ (AMRAP)
Then 5 x 10: TM 95 kg x 70% = 66.5 -> 67.5 kg
```

`fsl`, week 1:

```
Cycle 1, week 1
TM 95 kg, entered directly
TM 95 kg x 65% = 61.75 -> 62.5 kg
TM 95 kg x 75% = 71.25 -> 70 kg
TM 95 kg x 85% = 80.75 -> 80 kg
Last main set 5+ (AMRAP)
Then 5 x 5: TM 95 kg x 65% = 61.75 -> 62.5 kg
```

`fsl_amrap`, week 1:

```
Cycle 1, week 1
TM 95 kg, entered directly
TM 95 kg x 65% = 61.75 -> 62.5 kg
TM 95 kg x 75% = 71.25 -> 70 kg
TM 95 kg x 85% = 80.75 -> 80 kg
Last main set 5+ (AMRAP)
Then 1 x 5+ (AMRAP): TM 95 kg x 65% = 61.75 -> 62.5 kg
```

`fsl_amrap`, week 2:

```
Cycle 1, week 2
TM 95 kg x 70% = 66.5 -> 67.5 kg
TM 95 kg x 80% = 76 -> 75 kg
TM 95 kg x 90% = 85.5 -> 85 kg
Last main set 3+ (AMRAP)
Then 1 x 5+ (AMRAP): TM 95 kg x 70% = 66.5 -> 67.5 kg
```

Any variant, week 4 (deload):

```
Cycle 1, week 4
TM 95 kg x 40% = 38 -> 37.5 kg
TM 95 kg x 50% = 47.5 kg
TM 95 kg x 60% = 57 -> 57.5 kg
```

## 10. Worked examples: weights

All tables use the default bar and plates, a warm-up, and nearest rounding with ties down. The `bbb_*` rows apply to each of weeks 1-3. The supplemental variants are alternatives, shown together for testing. Values separated by `/` are consecutive sets; in the `fsl` row they are weeks 1, 2 and 3.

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
| 1-3 | `fsl` | 5 x 5 | 65 / 70 / 75 | 61.75 / 66.5 / 71.25 | 62.5 / 67.5 / 70 |
| 1-3 | `bbb_50` | 5 x 10 | 50 | 47.5 | 47.5 |
| 1-3 | `bbb_60` | 5 x 10 | 60 | 57 | 57.5 |
| 1-3 | `bbb_70` | 5 x 10 | 70 | 66.5 | 67.5 |

71.25 is halfway between 70 and 72.5; the tie goes down.

### 10.3 Squat, TM 285 lb

| Week | Block | Sets | % of TM | Exact | Rounded | Sent, kg |
| --- | --- | --- | --- | --- | --- | --- |
| 1-3 | Warm-up | 5, 5, 3 | 40 / 50 / 60 | 114 / 142.5 / 171 | 115 / 140 / 170 | 52.163 / 63.503 / 77.111 |
| 1 | Main | 5, 5, 5+ | 65 / 75 / 85 | 185.25 / 213.75 / 242.25 | 185 / 215 / 240 | 83.915 / 97.522 / 108.862 |
| 2 | Main | 3, 3, 3+ | 70 / 80 / 90 | 199.5 / 228 / 256.5 | 200 / 230 / 255 | 90.718 / 104.326 / 115.666 |
| 3 | Main | 5, 3, 1+ | 75 / 85 / 95 | 213.75 / 242.25 / 270.75 | 215 / 240 / 270 | 97.522 / 108.862 / 122.470 |
| 4 | Deload | 5, 5, 5 | 40 / 50 / 60 | 114 / 142.5 / 171 | 115 / 140 / 170 | 52.163 / 63.503 / 77.111 |
| 1-3 | `fsl` | 5 x 5 | 65 / 70 / 75 | 185.25 / 199.5 / 213.75 | 185 / 200 / 215 | 83.915 / 90.718 / 97.522 |
| 1-3 | `bbb_50` | 5 x 10 | 50 | 142.5 | 140 | 63.503 |
| 1-3 | `bbb_60` | 5 x 10 | 60 | 171 | 170 | 77.111 |
| 1-3 | `bbb_70` | 5 x 10 | 70 | 199.5 | 200 | 90.718 |

142.5 is halfway between 140 and 145; the tie goes down.

## 11. Worked examples: progression

### 11.1 Training max at the end of a lift's cycle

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
| Squat 285 lb, 270 x 0 | 0 reps, so (b): 256 | 256 | 285 | 255 |

### 11.2 Four lifts moving separately

A kilogram user with default settings and no supplemental work. TMs: press 60, deadlift 160, bench 95, squat 125. All lifts start in cycle 1, week 1, written `1.1`. Every write is accepted at once. Bench is not trained in the first calendar week.

| Day | Lift | Event | Outcome | Press | Deadlift | Bench | Squat | Next | Routine rewritten, main sets in kg |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Press | all sets | `complete` | 1.2 | 1.1 | 1.1 | 1.1 | Deadlift | Press: 42.5 / 47.5 / 55 |
| 2 | Deadlift | all sets | `complete` | 1.2 | 1.2 | 1.1 | 1.1 | Bench | Deadlift: 112.5 / 127.5 / 145 |
| 4 | Squat | all sets | `complete` | 1.2 | 1.2 | 1.1 | 1.2 | Bench | Squat: 87.5 / 100 / 112.5 |
| 8 | Press | all sets | `complete` | 1.3 | 1.2 | 1.1 | 1.2 | Bench | Press: 45 / 50 / 57.5 |
| 9 | Bench | first two sets only | `partial` | 1.3 | 1.2 | 1.1 | 1.2 | Bench | none |
| 11 | Bench | 80 x 3 on the last set | `complete_missed` | 1.3 | 1.2 | 1.2 | 1.2 | Deadlift | Bench: 67.5 / 75 / 85 |
| 11 | Bench | same workout delivered again | `stale` | 1.3 | 1.2 | 1.2 | 1.2 | Deadlift | none |
| 15 | Press | all sets | `complete` | 1.4 | 1.2 | 1.2 | 1.2 | Deadlift | Press: 25 / 30 / 35 |
| 16 | Squat | user skips the week | `skipped` | 1.4 | 1.2 | 1.2 | 1.3 | Deadlift | Squat: 92.5 / 105 / 117.5 |
| 22 | Press | deload done | `complete` | 2.1 | 1.2 | 1.2 | 1.3 | Deadlift | Press: 40 / 47.5 / 52.5 |

- The bench keeps the miss from day 11. If nothing changes, its TM drops to 85.5 kg when it leaves week 4.
- On day 22 the press starts cycle 2 with TM 62.5 kg while the bench is still in week 2 of cycle 1.

## 12. Worked examples: evaluating a workout

Bench, TM 95 kg, cycle 1, week 1. Prescribed: 62.5 x 5, 70 x 5, 80 x 5+. Sets are type `normal` unless marked `(warmup)`, `(failure)` or `(dropset)`. Matched positions count every logged set. No row changes any other lift.

| Logged sets (kg x reps) | Case | Matched | Outcome | AMRAP | Bench is then in |
| --- | --- | --- | --- | --- | --- |
| 62.5x5, 70x5, 80x8 | as written | 1, 2, 3 | `complete` | 80x8 | week 2 |
| 62.5x5, 70x5, 80x8 (failure) | AMRAP marked as failure | 1, 2, 3 | `complete` | 80x8 | week 2 |
| 40x5 (warmup), 62.5x5, 70x5, 80x6, 60x9 (dropset) | warm-up and drop set | 2, 3, 4 | `complete` | 80x6 | week 2 |
| 62.5x5, 70x5 | stopped early | none | `partial` | - | week 1 |
| 62.5x5, 70x5, 80x3 | missed minimum | 1, 2, 3 | `complete_missed` | 80x3 | week 2 |
| 62.5x5, 70x5, 80x0 | failed attempt, 0 reps | 1, 2, 3 | `complete_missed` | 80x0 | week 2 |
| 62.5x5, 70x5, 85x1, 80x7 | extra heavy single | 1, 2, 4 | `complete` | 80x7 | week 2 |
| 65x5, 70x5, 80x6, 62.5x5, 62.5x5 | first set heavier, then FSL | 1, 2, 3 | `complete` | 80x6 | week 2 |
| 62.5x5, 70x5, 77.5x9 | last set too light | none | `off_plan` | - | week 1 |
| 62.5x5, 70x5, 80x3, 80x5 | second attempt | 1, 2, 3 | `complete_missed` | 80x3 | week 2 |
| 70x5, 80x5, 47.5x10, 47.5x10 | first set skipped, then BBB | none | `off_plan` | - | week 1 |
| 62.5x5, 70x5, 82.5x6 | last set heavier | 1, 2, 3 | `complete` | 82.5x6 | week 2 |
| 80x5, 70x5, 62.5x5 | descending order | none | `off_plan` | - | week 1 |

## 13. Decisions

| ID | Question | Recommendation |
| --- | --- | --- |
| D1 | Day order | Press, deadlift, bench, squat |
| D2 | TM ratio | 90% default, 85% selectable |
| D3 | 1RM estimate | 1 rep counts as tested; 2-10 reps accepted |
| D4 | TM grid | Down to 0.5 kg / 1 lb |
| D5 | Deload placement | Every 4th week of each lift |
| D6 | Warm-up sets | Preference, on by default |
| D7 | Supplemental defaults | `none`; `bbb_50` suggested for BBB, no ramp; FSL 5 x 5 |
| D8 | Supplemental in deload | None |
| D9 | Metric increments | +2.5 / +5 kg |
| D10 | Missed minimum reps | Drop the TM by 10% |
| D11 | When the drop applies | When that lift leaves week 4 |
| D12 | Plate model | Denominations without counts |
| D13 | Rounding mode | Nearest, ties down |
| D14 | `weight_kg` precision | 3 decimals |
| D15 | What moves the program | **DECIDED 2026-12-23:** each lift on its own |
| D16 | Workout not from a Ninety routine (`routine_id`) | Ignored; user can count it manually |
| D17 | Session with missed reps | Advances its lift, recorded as a miss |
| D18 | Lighter than prescribed | Does not advance; user can override |
| D19 | Supplemental required | No |
| D20 | Effect of a skip | TM of that lift is held; a missed day has no effect |
| D21 | Workout edited after counting | Ignored; user can undo |

## 14. Out of scope

- 5's PRO, leader/anchor blocks, 7th-week protocol, TM test week.
- Joker sets, Second Set Last, Boring But Strong, Widowmakers, BBB with the opposite lift, an automatic BBB ramp.
- Whole-week advancement, where all four lifts move together (D15).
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

Hevy API facts come from `docs/HEVY-API-NOTES.md`. Still to test: whether `routine_id` survives when the user edits a workout, how a pinned note and `rep_range` look in the app, whether 0 reps can be logged, and the precision question in section 7.4.
