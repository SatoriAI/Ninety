# Deleting the account and its data

**Needs:** an account with a program, changes and at least one workout record. This is the last scenario of a run: the account is gone afterwards.

| # | Who | Step | Expected |
| --- | --- | --- | --- |
| 1 | agent | With the session, read the program, the changes and the workouts. | All there. |
| 2 | owner | Settings: delete the account (two steps), having read what the screen says stays in Hevy. | Signed out. |
| 3 | agent | Use the old session token on every read. | 401 on each. |
| 4 | owner | Open the Hevy app. | The Ninety folder and its routines are still there, unchanged; nothing else changed. |
| 5 | owner | Finish a workout in Hevy. | Nothing happens in Ninety; no record is made (the deployment's logs name no user). |
| 6 | owner | Sign in with Hevy again. | A new, empty account: no program, no changes, no workouts. |
| 7 | owner | Set up a program again. | The first change takes a new copy and creates routines; the old Ninety routines in Hevy are the user's now and are not touched (the account may then hold more than four Ninety-looking routines; say what Hevy shows). |
| 8 | owner | In Hevy's settings, remove Ninety's access. | Ninety cannot read or write for that user any more. |

**Result:** not run yet.
