# Hevy API notes

Working notes on the Hevy public API as used by Ninety. The facts below were read from developers.hevy.com on 20 December 2026. Re-check them against the documentation before relying on them, and record every correction here with the date.

## Facts

- **Base URL:** `api.hevyapp.com`.
- **Resources:** workouts (read, write, count, events), routines (`GET`, `POST`, `PUT`; no `DELETE`), routine folders, exercise templates, exercise history, user info.
- **Set fields:** `weight_kg`, `reps`, `distance_meters`, `duration_seconds`, `custom_metric`, `rep_range`. Workout sets also carry `rpe`. Weights are always in kilograms.
- **OAuth:** access tokens live for 1 hour. Refresh tokens rotate and are single-use.
- **Scopes Ninety requests:** `read-workout`, `read-routine`, `modify-routine`, `read-exercise`. Nothing else.
- **Webhook:** `POST` on `workout.created` with `workoutId` and `userId`. Signed in the `Hevy-Signature` header: HMAC SHA-256 of the raw body, keyed with the client secret. The endpoint must answer 200 within 5 seconds. Retries after 1, 5 and 15 minutes.
- **Rate limits:** 1000 requests per 5 minutes per IP; `POST` routines 40 per 5 minutes; `PUT` routine 20 per 5 minutes per account.
- **Review:** an OAuth app works for 10 accounts immediately. Opening it to everyone requires a review by Hevy.
- **Plans:** creating an integration requires Hevy Pro. Users of the integration do not need Pro. A free Hevy account is limited to 4 routines, so Ninety never needs more than 4.
- **Routine write-back:** after a workout Hevy updates the routine values by default. The user can switch this off on the save screen.
- **Developer terms:** no combining data across users, no selling data, no training models on user data. AI features may only answer what the user asked for, with providers and retention disclosed.

## Open questions

Answer each one with a test before writing code that depends on it. Record the answer, the date and how it was tested.

1. **Review requirements.** What exactly does Hevy ask for in the review request (privacy page URL, description, screenshots)? Answer first; the request is on the critical path.
2. **Webhook ordering.** In what order do the webhook and Hevy's own routine write-back happen, and can our `PUT` be overwritten? If yes: write with a delay and verify by reading back.
3. **Workout to routine.** How is a workout linked to the routine it came from: a field in the workout, or matching by exercises?
4. **Where the calculation goes.** Where do the calculation and the AMRAP marker fit: the exercise note in the routine, or something at set level? What is the length limit?
5. **Open routine.** What does the user see in the Hevy app after a `PUT` to a routine they have open?
6. **Edited workouts.** What should happen when the user edits or deletes a workout after it was recalculated? Which events does the API send?
7. **Webhook payload.** Record one real payload and its headers from staging (with identifiers scrubbed) and document the shape here.

## Constraints we impose on ourselves

- Workout history is read-only. Ninety never creates, edits or deletes workouts.
- Writes go only to the Ninety folder and to routines Ninety created.
- Real API access happens only from staging.
