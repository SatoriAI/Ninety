# Ninety

Percentage-program engine for Hevy. Ninety writes 5/3/1 routines into Hevy with every weight already calculated, then recalculates the next session after each workout.

## Run it locally

You need [uv](https://docs.astral.sh/uv/), Node 22.13 or later in the 22 line, Docker and `make`.

```
make install
make db
make check
make dev
```

The API answers on `http://localhost:8810/health`.

To run the app in a browser with reload, start it beside the API with `cd app && npm start`. It reads `EXPO_PUBLIC_API_URL` from `.env`.
