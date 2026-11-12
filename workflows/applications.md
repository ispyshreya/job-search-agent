# Workflow: preparing applications

The agent **prepares** applications and the user **submits** them. This boundary is fixed. See `safety.md`.

## Prepare an application package
1. **Confirm the posting is live.** Open the URL. If it's gone, mark the row `closed` with the note "posting removed".
2. **Materials:** a tailored resume and a cover letter if needed, per `resume-tailoring.md`, plus a draft-check.
3. **Answers:** pull from `application.standard_answers`. Draft any custom questions and mark them for review.
4. **Write `<data>/materials/<company>-<role>/application.md`** with:
   - the apply link
   - which files to attach
   - every form answer, in order
   - anything the user must supply themselves (account creation, passwords, assessments, references, salary questions not covered by standard answers)
5. **Update the tracker:** `jsa track update <id> --status drafted --note "package ready"`.

## Prefilling the form in the browser
Do this only if `permissions.may_fill_forms` is true and a browser tool with file upload is available.
- **Work in the user's browser.** Fill every field you have an approved answer for. Attach files.
- **Default answers:**
  - **Privacy and data-processing acknowledgments:** tick them only if the profile has a standard answer approving this. Otherwise leave them for the user.
  - **Demographic / EEO / veteran / disability:** follow `application.demographic_questions` (default: decline to answer).
  - **Marketing and SMS opt-ins:** No.
- **Don't do these:**
  - Never press Submit, Apply or Send, or anything that finalizes.
  - Never create an account or enter a password.
  - Never solve a CAPTCHA.
  - Never enter government IDs, date of birth or bank details.
- **Account-walled portals** (Workday, iCIMS, Taleo, SuccessFactors and similar, when they require sign-in): stop. Set status `needs-user` with the note "needs account".
- **Before calling a form ready,** sweep it for empty fields, required or optional. List anything you couldn't answer.
- **Hand it over:** set the status to `ready-to-submit` and tell the user which tab is ready and what to check.
- **Common ATS quirks** are in `ats-playbooks.md`.
- **Many tabs:** browsers may discard background tabs and lose form state. Work in batches of about 10, and have the user submit as you go.

## After the user submits
They tell you, or a confirmation email arrives (inbox check). Then run `jsa track update <id> --status applied --set next_action="follow up" --set next_action_date=<today + followup.days_after_apply>`.

## Outreach (recruiters and hiring managers)
- **Draft only.** The user sends it.
- **Keep it short:** who they are, what they want, one specific reason, the ask.
- **Off-limits:** never draft to anyone in `application.people_to_avoid`, and never mention `private_topics`.
- **Track it:** log who was drafted to, and when, in the tracker's `contact` and `notes` fields.
