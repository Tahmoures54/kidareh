# KiDareh performance and load testing

## Purpose

This suite measures anonymous, read-only marketplace browsing under concurrent load. It is a first capacity baseline, not a certification that the service can support a particular number of registered users.

## Why this first test is read-only

The app uses PostgreSQL at runtime, Redis is optional, and the current architecture notes say shared Redis/cache behaviour and multi-instance operation have not yet been verified in production. Preview database isolation has also not been proven. Therefore the initial test intentionally avoids OTP/SMS, account creation, seller writes, messages, uploads, promotions, payment callbacks, and admin mutations.

## Prerequisites

- Run against a dedicated staging deployment with its own PostgreSQL database and test data.
- Confirm staging does not share the production `DATABASE_URL`, Blob token, SMS credentials, payment credentials, or Redis namespace.
- Install k6: https://grafana.com/docs/k6/latest/set-up/install-k6/
- Use a machine/network capable of generating the planned load; the load generator itself can become the bottleneck.
- Never put credentials or secrets in command history, scripts, or result files.

## Start small

PowerShell:

```powershell
$env:BASE_URL = "https://YOUR-ISOLATED-STAGING-URL"
$env:MAX_VUS = "10"
$env:HOLD = "1m"
k6 run tests/performance/k6/marketplace.js
```

Then repeat with `MAX_VUS=50`, `100`, `250`, `500`, and `1000`, increasing only after the previous run is healthy. For a first pass, keep `HOLD=1m`; use 2-5 minutes for a sustained run after the baseline is understood.

The script blocks known production hostnames unless `ALLOW_PRODUCTION=I_HAVE_APPROVAL` is explicitly supplied. Do not use that override for ordinary tests. A Vercel preview hostname is not automatically safe: verify its database and integrations are isolated first.

## What is measured

- HTTP request failure rate
- p50/p90/p95/p99 latency and throughput (k6 summary)
- Per-endpoint request duration
- Failed checks and status codes

The script writes `load-test-summary.json` in the current working directory. Treat it as test output; do not commit it if it contains environment details.

## Initial pass criteria

These are provisional product targets, not current measured results:

- HTTP error rate below 1%
- p95 below 1.2 seconds and p99 below 2.5 seconds for these public read endpoints
- No sustained 429, 5xx, timeout, or database connection errors
- No monotonic latency growth during the hold period
- Application and database return to baseline after ramp-down

A run that misses a target should be investigated, not repeated at higher load.

## Required observations

During each run, capture Vercel function duration/concurrency/429/5xx, PostgreSQL active and waiting connections, CPU, memory, slow queries, connection pool saturation, Neon compute/connection limits, Redis health if enabled, and Blob request/error metrics. The k6 client report alone cannot identify the bottleneck.

## Capacity test sequence

1. Smoke: 1 VU for 30 seconds.
2. Baseline: 10 VUs.
3. Step load: 50, 100, 250, 500, then 1,000 VUs.
4. Soak: 100-250 VUs for 15-30 minutes after step-load stability.
5. Spike: only on isolated staging, briefly ramp from baseline to the highest previously stable level.
6. Authenticated journeys: separate test with pre-created synthetic accounts and a test OTP provider; do not send real SMS.
7. Write paths: separate disposable database and synthetic sellers/listings; verify cleanup and idempotency before enabling.

## Important interpretation

Virtual users are not the same as simultaneous requests or registered users. This script issues five public GET requests per iteration and then sleeps 1-3 seconds. Production capacity depends on the real mix of browsing, search, login, seller editing, image delivery, database query cost, cache hit ratio, and hosting limits.

The repository's production-readiness checklist already identifies the need for a database load test and a verified isolated staging database. Until those prerequisites are proven, no safe claim about supporting thousands of users can be made.
