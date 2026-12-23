# Ninety

Percentage-program engine for Hevy. Ninety writes 5/3/1 routines into Hevy with every weight already calculated, then recalculates the next session after each workout.

## Run it locally

You need [uv](https://docs.astral.sh/uv/), Docker and `make`.

```
make install
make db
make check
make dev
```

The API answers on `http://localhost:8810/health`.
