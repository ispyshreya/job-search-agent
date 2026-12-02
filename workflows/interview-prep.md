# Workflow: company research and interview prep

Set depth with `application.interview_prep.depth`: brief is about 1 page, standard about 2, deep about 4. Write the brief to `<data>/materials/<company>-<role>/interview-prep.md`.

## Research (cite sources)
- **The company in one sentence,** in plain words the user can say out loud.
- **The story that matters now:** recent funding, launches, contracts, leadership changes, layoffs, pivots, lawsuits. Use the last 12 months; prefer primary sources.
- **Business model:** customers, competitors, size, ownership.
- **The role:** the posting's duties and requirements, and who it likely reports to.
- **The people:** interviewers, if known (title and background only; nothing personal).
- **Watch-outs:** controversies, short-seller reports, high turnover signals. Note them neutrally so the user isn't surprised.
- **Logistics:** where the job is based (onsite/hybrid/remote; check the posting carefully), travel, and pay range if posted.

## Prep content
1. **Why you fit, lead with these.** 3–4 points, each tied to a verified fact or position.
2. **Likely questions,** each with an answer outline drawn from verified facts in STAR form (Situation, Task, Action, Result):
   - role-specific questions
   - behavioral questions
   - "tell me about yourself"
   - "why are you leaving"
3. **Gaps and how to address them honestly.** From the evaluation's ❌/⚠️ items.
4. **Smart questions to ask them.** 4–6, specific to the company's current story.
5. **Compensation.**
   - The profile's floor and target, adjusted for the job's location if there's an override.
   - A suggested range to give if asked.
   - Whether to defer ("I'd like to learn more about the role first").
6. **Extras the profile asks for,** such as a cost-of-living comparison or commute time.
7. **Reminders:** never mention `private_topics`, and keep it short and concrete.

## Skill-gap preparation checklist
Make this for every recommended job that has skill gaps, even before an interview is scheduled. Save it to
`<data>/materials/<company>-<role>/prep-checklist.md`. Keep it concise: at most five items, most important first.
For each gap: the requirement and its level, what the user already has that transfers (cite facts), one concrete
thing to study or practise, and how they'll know they're ready. These are suggestions: never describe a course, skill
or lab the user hasn't completed as done. Add it to the resume or answers only after the user confirms completing it.

## After the interview
- Ask how it went, then run `jsa track update <id> --status interviewing --note "<stage>: <how it went>; next: <step>"`.
- **Thank-you note:** draft one if the user wants it. They send it.
- **Next action:** set `next_action_date` to `followup.days_after_interview` from today.
