# Dhi release forecast from real pace

## Why
Dhi's release forecast was only a scheduled prompt to an advisor. The company owner needs a date computed from what the AI projects have actually finished, and a view across all projects of which are held up or late.

## What changes
- `dhi.forecast` (Dhi only): per AI project, open tasks, blocked and waiting-on-person counts, pace (tasks finished per day over the last 14 days, from the run log), forecast finish, the matching release target and slip, and a status: held, late, no_pace, ok, done.
- Tasks carry no estimates, so the basis is task count, not hours. Stated in the answer (`basis`).
- Dhi: a Forecast tab in Products.

## Out of scope
Hour-based forecasts (needs estimates), per-person capacity, the Dharma side of a project.
