# Workflow: scheduled runs

Scheduled runs are unattended, so they can't ask for approval. They may also run with fewer tools and different permissions than an interactive session, and may not load personal skills. So:

1. **Generate a self-contained prompt.** Run `jsa schedule render <task> [--out file]`. It includes the engine path, the user id, the exact commands, the safety rules and the notification policy.
2. **Create the scheduled task** in the user's Claude environment with that prompt:
   - **Claude desktop app (Cowork / Code tab):** ask Claude to "create a scheduled task" with the prompt and a time, or use the app's Scheduled tasks UI. These run on the user's computer, so they can reach the local engine and data.
   - **Claude Code CLI:** `/schedule` creates cloud routines. Cloud runs **cannot** see local files, so the local tracker and profile aren't available. Use the desktop app's local scheduled tasks, or keep your data in a synced repository and point `--home` at it.
3. **Confirm the run's prerequisites:**
   - Python and the engine path exist on the machine that runs it.
   - Web search is available for `daily-search` and `career-page-watch`. Without it, only ATS sources run.
   - An email connector is authorized for `inbox-check`.
   - Notifications are enabled if the user wants alerts.

## Supported tasks
| Task | Needs | What it does |
|---|---|---|
| `daily-search` | Engine; web search optional | `discover --add` plus up to 5 web searches; writes `reports/<date>-daily-search.md` |
| `career-page-watch` | Engine; web fetch/browser for non-ATS pages | Checks configured boards and career pages for new postings |
| `followup-check` | Engine | Lists follow-ups due, with drafted notes for the user to send |
| `deadline-check` | Engine | Flags tracked postings with deadlines in the next 3 days |
| `inbox-check` | Email connector (read-only) | Updates tracker statuses from recruiter and ATS emails |
| `weekly-report` | Engine | Saves the pipeline report with a recommended focus |

## Not supported unattended
These always need the user present:
- submitting applications
- sending follow-ups
- filling forms
- anything that needs a login

Scheduled tasks prepare these and put them under "Needs you" in the report.
