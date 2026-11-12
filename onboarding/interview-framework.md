# Interview framework

This is a map, not a script. Ask what this person needs, in this order, and skip what the documents already answer.

**Each group has three parts:**
1. **Must learn:** the core facts.
2. **Ask if relevant:** adaptive follow-ups, triggered by earlier answers.
3. **Done when:** the condition to move on.

## A. Situation (always first; short)
**Must learn:**
- Name and preferred name
- Where they live now
- Current employment status
- Why they're looking
- Their timeline: start date, notice period, anything that fixes the date, like a bonus, lease, graduation or visa
- Work authorization in the country or countries they're targeting

**Ask if relevant:**
- **Employed:** is the search confidential? This decides whether the agent may ever mention their current employer, and "may we contact your current employer" answers.
- **Unemployed:** how urgent is it? This decides whether to favor speed or fit.
- **Student or new graduate:** graduation date, internships, GPA (only if they want it used).
- **Career changer:** what they're moving from and to, and what transfers. Note the titles they're leaving; those postings get blocked or capped (see `profile-generation.md`).
- **Returning after a gap:** how they want the gap framed (never invent a reason).
- **Needs visa sponsorship:** this becomes a hard filter on postings that say "no sponsorship".

**Done when:** you know the timeline and any hard logistics.

## B. Background (fill gaps from the documents only)
**Must learn:**
- Years of relevant experience
- Positions: title, employer, dates, a one-line scope
- Education
- Licenses and certifications, with status
- Core skills and tools
- 3–8 quantified accomplishments, if the resume didn't supply them

**Ask if relevant:**
- **Regulated fields** (healthcare, law, engineering, finance, trades, teaching, aviation, transport): licenses, jurisdiction, expiry, and whether a license is required for target roles.
- **Government, defense, security:** clearance level and status (never ask for details beyond level and whether it's active).
- **Creative and technical roles:** portfolio, GitHub, publications or patents.
- **Executives:** scale managed (budget, headcount, P&L), board exposure, notable transactions.
- **Trades and field work:** union membership, equipment, shift availability, physical requirements, driver's license class.
- **Academia and research:** publications, grants, teaching record.

**Accomplishments:** ask "what's a result you're proud of, with a number if possible?" Record each as a fact with its source. Never round up, combine, or embellish.

**Done when:** you could write a truthful 5-line professional summary.

## C. Objectives
**Must learn:**
- Target titles (2–6 variants)
- Target industries, and any to avoid
- Desired seniority
- Employment types
- Remote / hybrid / onsite
- Locations, with a priority order, and the maximum commute
- Willingness to relocate, and on what conditions
- Compensation: the walk-away floor and the target, in their currency and period (hourly or annual)

**Ask if relevant:**
- **Several locations with different costs of living:** a floor per location (location overrides).
- **Commission, bonus or equity roles:** how much variable pay is acceptable.
- **Specific companies to target**, and companies or networks to avoid (former employers, competitors, people they shouldn't be seen talking to).
- **Company size or stage preference.**
- **Mission or values constraints**, such as no tobacco, or public sector only.
- **What the work itself should be like.** Collect keywords for the kind of work they want and don't want, for example "hands-on, customer-facing, field" vs "pure desk, cold calling, on-call".
- **Long-term goals.** Record them, but ask whether they may ever be mentioned to employers. If not, they go in `private_goals` and `private_topics`.

**Ambiguity examples:**
- "Senior": confirm with the years range they'd accept on a posting.
- "Good pay": get a number.
- "Near me": get minutes of commute and the mode of travel.

**Done when:** you could hand a recruiter a one-paragraph brief.

## D. Priorities and dealbreakers (this builds the scoring)
1. **Dealbreakers.** Ask: "What would make you skip a job no matter what?" These become hard filters, for example "requires relocation", "under $X", "night shifts", "requires a license I don't have", "travel over 50%".
2. **What matters most.** Ask them to rank the remaining factors: title fit, type of work, location, pay, seniority match, remote arrangement, company, travel, industry. Turn the ranking into weights. Top 2 ≈ 3, middle ≈ 2, the rest ≈ 1.
3. **Caps.** Ask: "Is anything acceptable but never top-tier?" For example "large companies at most 5/10", or "roles outside my home state at most 6/10".
4. **Nudges.** Ask: "Anything that should bump a job up or down a little?" These become adjustments, for example +1 for tuition reimbursement, −1 for "fast-paced startup".
5. **Experience tolerance.** Ask: "If a posting asks for more years than you have, how far is still worth applying?" This sets `max_years_required` and `stretch_years`.

**Done when:** you can state their ranking back in one sentence and they agree.

## E. Where to search
- **Boards they already use or trust:** LinkedIn, Indeed, niche boards (healthcare, government, nonprofit, creative, academic, trade-specific).
- **Target companies:** find each one's ATS board, and confirm with them which to watch. See `profile-generation.md` for how to find board ids.
- **Recency:** how far back to look (default 14 days).
- **Frequency:** on demand, daily, weekdays, or weekly.

## F. Applications
- **Master resume:** the path or the file they provided. Preferred format and length. How much tailoring they want (none, light, moderate, full).
- **Cover letters:** never, when required, for strong matches, or always. Also length and tone.
- **Writing voice:** ask for adjectives, or a sample they like. Things to avoid (buzzwords, self-praise, exclamation points).
- **Standard answers** to common application questions: work authorization, sponsorship, notice period, willingness to relocate, salary expectations (or "prefer to discuss"), "may we contact your current employer".
- **Demographic and EEO questions:** decline (default), ask each time, or use stored answers.
- **Follow-up cadence:** days after applying, days after an interview, the maximum number of follow-ups.
- **Interview prep depth** (brief, standard, deep), plus extras like a salary benchmark, commute check, or cost-of-living comparison.

## G. Permissions and automation
- **Browser tools.** If available, may the agent prefill application forms? It never submits.
- **Email.** If a connector is available, may the agent read job-related email to update statuses? This is read-only.
- **Scheduled runs:** which ones (daily search, career-page watch, follow-up check, deadline check, inbox check, weekly report) and when.
- **Notifications:** only when something changes, always, or never.
- **Confirm the locked approvals.** Tell them the agent will always ask before it submits, sends, contacts anyone, shares their data, accepts offers or makes commitments, and that this can't be turned off.

## Keeping it short
- **Documents first.** A good resume answers most of group B.
- **Offer defaults** when the user has no strong opinion ("I'll start with a 14-day lookback and light tailoring; we can tune it").
- **Combine groups** for simple cases. A new graduate with one target role can do C+D together.
- **Never skip D.** Dealbreakers and the ranking drive every recommendation.
