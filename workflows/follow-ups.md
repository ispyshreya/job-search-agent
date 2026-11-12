# Workflow: pipeline review and follow-ups

## Pipeline review
- **`jsa report`:** status counts, response rate, the best unapplied matches, and follow-ups due. Add `--save` to write it to `reports/`.
- **Add judgement on top:**
  - Is the pipeline thin? (Fewer than 5 open applications usually means: search more.)
  - Is the response rate low? (After about 20 submissions with no responses, revisit targeting or materials.)
  - Are strong matches sitting unapplied?
- **Recommend 3–5 concrete actions for this week.**

## Follow-ups
`jsa followups` lists:
- applications with no update after `followup.days_after_apply` days
- interviews with no news after `followup.days_after_interview` days
- rows whose `next_action_date` is within 2 days or past
- application deadlines within 3 days

For each item:
1. **Count earlier follow-ups** (in the row's notes). Respect `followup.max_followups`. Past the limit, suggest moving on, i.e. status `on-hold` or `closed`.
2. **Draft a short note** (2–4 sentences, in the user's voice): a reference to the role, one new piece of value or a brief restatement of interest, and the ask. Never mention `private_topics`.
3. **Leave the sending to the user.** After they confirm they sent it: `jsa track update <id> --note "follow-up #n sent" --set next_action_date=<+N days>`.

## Status vocabulary
| Status | Meaning |
|---|---|
| `new` | found, not yet acted on |
| `drafted` | materials prepared |
| `ready-to-submit` | form prefilled; the user needs to submit |
| `needs-user` | blocked on the user (account wall, missing info) |
| `applied` | submitted |
| `interviewing` | any active process step (screen, assessment, interviews) |
| `offer` | offer received |
| `accepted` | offer accepted |
| `closed` | rejected, filled or removed |
| `withdrawn` | the user withdrew |
| `on-hold` | paused |
| `skipped` | decided not to apply |

The `status` field holds only the status word. Its date goes in `status_date`, and all details go in `notes`.
