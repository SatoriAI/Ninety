# After a workout

**Needs:** an account with a program whose routines Hevy holds; the webhook configured; both workers running. The workout in step 1 is a real one, planned with the owner.

| # | Who | Step | Expected |
| --- | --- | --- | --- |
| 1 | owner | Start a workout in Hevy from a Ninety routine, do every main set as planned (the last set with as many reps as done), finish. | Nothing changes in Hevy at once. |
| 2 | owner | Open the app within a minute. | A proposal for that lift: the verdict of the workout in words, the lift before and after, the next session's routine before and after with every weight explained. |
| 3 | owner | Check the next week's weights by hand against the rules. | Equal. |
| 4 | owner | Accept (two steps). | The change: the routine `written`. In Hevy the routine now holds the next session; the other three are unchanged. The workout itself in Hevy's history is unchanged. |
| 5 | agent | Read the workout record and the change through the deployment. | The workout is `counted` and names the proposal; the change holds the calculation; no logged set is stored (the record has no sets). |
| 6 | owner | Do a second workout for another lift; reject its proposal. | The lift does not move; the routine in Hevy is unchanged; the workout is `rejected`. |
| 7 | owner | On that workout, ask for it to be judged again; accept. | It counts now. |
| 8 | owner | Settings: switch automatic mode on (read what the screen says first). Do a workout for a third lift. | Within a minute, without opening the app, the routine in Hevy holds the next session. The change log shows a change applied by Ninety, with its calculation. |
| 9 | owner | With automatic mode on, ask for the workout rejected in step 6 to be judged again (reject it first if it was accepted). | A proposal that waits; nothing is written by itself. |
| 10 | owner | Switch automatic mode off. Do a workout. | A proposal waits; nothing is written until it is accepted. |
| 11 | agent | Deliver the same webhook request twice (replay from the deployment's own record is not available: not done unless Hevy redelivers). | One workout record, one proposal. |

**Result:** not run yet.
