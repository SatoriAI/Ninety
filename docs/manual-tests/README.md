# Manual tests

Each large feature is checked by hand on the deployed environment, on a commit from `main`, after it was deployed. A run against a local server with the stand-in for Hevy is not a manual test and is never reported as one.

- A scenario lists steps and the expected result of each. **Who** says who can do the step: `agent` (a headless browser, the REST API, a routine read back from Hevy through the deployment) or `owner` (signing in with Hevy, a physical phone, the Hevy app, a real workout).
- A step that cannot be done is written down as "not done" with the reason. It is never simulated.
- "Seen in Hevy" in an agent's evidence means the answer of a read of the routine through the deployment. Only the owner can say what the Hevy app shows.
- A result is one line at the end of the scenario: date, commit, passed or failed, and which steps were not done. Raw evidence is not kept in this repository.
- Before any step that writes to Hevy for the first time on an account: note the routines and folders the account has, so that it can be seen afterwards that nothing but the Ninety folder and its routines changed.

| Scenario | Feature |
| --- | --- |
| [sign-in.md](sign-in.md) | Sign in with Hevy, sessions, signing out |
| [first-program.md](first-program.md) | Setting up a program and the first write of routines |
| [after-a-workout.md](after-a-workout.md) | Webhook, judging, proposal, accepting, automatic mode |
| [partial-workout.md](partial-workout.md) | A workout that does not move a lift, and counting it by hand |
| [undo.md](undo.md) | Undoing the last change |
| [preview.md](preview.md) | The preview without signing in |
| [demo.md](demo.md) | A demo program and simulated workouts |
| [delete-account.md](delete-account.md) | Deleting the account and its data |
