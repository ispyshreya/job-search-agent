# Scheduled tasks

The agent can run unattended searches and checks when your Claude environment supports scheduled tasks.

## Supported tasks
| Task | What it does | Needs |
|---|---|---|
| `daily-search` | Pulls ATS sources, runs up to 5 web searches, scores, adds matches to the tracker, writes a report | Engine. Web search for open-web results. |
| `career-page-watch` | Checks configured company boards and career pages for new postings | Engine. Web fetch or browser for non-ATS pages. |
| `followup-check` | Lists follow-ups due, with drafted notes for you to send | Engine |
| `deadline-check` | Flags tracked postings with deadlines in the next 3 days | Engine |
| `inbox-check` | Reads job email **read-only** and updates tracker statuses (interview, rejection, confirmation) | An email connector (e.g. Gmail) authorized in your Claude app |
| `weekly-report` | Saves a pipeline report with a recommended focus | Engine |

Task names describe the job, not the cadence. Any task can be scheduled at any interval; for example, `daily-search` can run weekly.

## Setting one up
1. Generate the prompt:
   ```bash
   python jsa.py --user <id> schedule render daily-search --out daily-search.txt
   ```
   The prompt is self-contained: the engine path, your user id, the exact commands, the safety rules and the notification policy. It doesn't depend on your personal skill being loaded, because scheduled runs may not load it.
2. Create the scheduled task in your Claude app:
   - **Claude desktop app:** open Scheduled tasks, or ask Claude to "create a scheduled task that runs every weekday at 8am with this prompt". Local scheduled tasks run on your computer, so they can reach the engine and your data folder.
   - **Claude Code CLI `/schedule`:** this creates **cloud** routines. They run on remote infrastructure that can't see your local files, so the tracker and profile aren't available. Use local scheduled tasks instead. If you must use cloud routines, keep `JSA_HOME` in a private git repository the routine clones, and expect to commit tracker changes back. This setup isn't tested.
3. Record the schedule in your profile (`automation.schedules`) so the agent knows what's running.

## Limits
- **Different permissions.** Scheduled runs may have fewer tools or different permission settings than interactive sessions. If a tool is missing, the run says so in its report instead of pretending.
- **Prepare-only.** A scheduled run can't ask for approval, so it never submits, sends, fills forms or contacts anyone. Those items go under "Needs you" in the report.
- **The computer must be on** for local tasks. The Claude app must be running and the computer awake.
- **Rate limits.** Keep the open-web part small (5 searches per run is the default).
- **Draft profiles block scheduled runs.** If you edited your profile and didn't re-approve it, `schedule render` and `discover` refuse to run.

## What's tested
- Prompt generation for all six tasks is unit-tested: each prompt is self-contained, carries the safety rules, and is refused for a draft profile.
- The commands the prompts call (`discover`, `followups`, `report`, `track update`) are tested end to end against mock data.
- Creating a live scheduled task in a Claude app isn't covered by automated tests, because that needs the app's own scheduler. See [testing.md](testing.md).
