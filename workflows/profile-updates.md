# Workflow: updating the profile

People's goals change: a new target role, a move, a pay change, a lesson from interviews. Changes go into the profile, so every future run uses them.

1. **Pin down the change.** Ask one or two questions if it's vague. For example, "open to Denver too": as primary or secondary? With a different pay floor?
2. **Show the change before applying it.** List the exact fields with old → new values, e.g. `objectives.locations: + {name: Denver, priority: secondary}`.
3. **On the user's OK:** edit `profile.yaml`, then run `jsa profile touch --change "<one line>"`. That logs the change and drops the profile back to draft. Then run `jsa profile validate`.
4. **Re-approve.** Show the changed section of `jsa profile summary` and ask the user to confirm, then run `jsa profile approve`. Small edits to an approved profile still need this one confirmation. It keeps the user in control of what drives the search.
5. **Offer a re-score.** If evaluation-related fields changed (criteria, filters, locations, pay, titles), offer to re-evaluate open tracker rows.
6. **The skill needs no regeneration.** It reads the profile at runtime. Regenerate only after an engine upgrade: `jsa skill install --force`.

## Big pivots
A new career direction, such as a change of industry or function, is effectively a new onboarding for groups C and D. Run those parts of the onboarding interview again (`/job-search-setup`), and keep the background as-is.

## New documents
For a new resume or certification:
1. Extract it.
2. Diff it against `background`.
3. Propose additions as facts (`source: resume`).
4. After the user confirms, mark them `verified: true`.
