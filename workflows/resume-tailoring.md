# Workflow: resume and cover-letter tailoring

**The one rule:** every claim must trace back to the profile. Verified facts (`background.facts` with `verified: true`) and the listed positions, education and credentials are the only raw material. Tailoring changes **selection, order, emphasis and wording**. It never changes the facts.

## Resume tailoring
1. **Read the inputs:** `application.resume` (master file, format, tailoring level, page limit, style notes) and the target posting.
2. **Extract the posting's top 5–8 requirements and keywords.**
3. **Map each requirement** to the profile facts and positions that support it. Note any requirement with no support. That's a gap; tell the user, and never fill it.
4. **Apply the tailoring level:**
   - **none:** recommend which existing resume version to send. No edits.
   - **light:** reorder bullets and skills, adjust the summary line, mirror the posting's terminology where it's truthfully equivalent.
   - **moderate:** rewrite the summary and up to ~8 bullets using verified facts, and swap in more relevant facts.
   - **full:** a new version built for this job, still only from verified facts.
5. **Wording rules.** No inflated verbs: "led" only if the fact says led. Keep numbers exactly as recorded. Don't turn "contributed to" into "owned". Follow `application.writing_style`.
6. **Output:**
   - Write to `<data>/materials/<company>-<role>/resume.<ext>`. Use the docx skill if available and the format is docx; otherwise write markdown.
   - Never overwrite the master resume.
7. **Run `jsa draft-check <file> --job-file <job.json>`.** Fix every flagged item, or explain it to the user, before presenting the draft.
8. **Present the result:** a short list of what changed and why, the gaps you could not address, and the file path.

## Skills: strongest truthful version
`background.skill_entries` is the user's internal record: where each skill was used and how independently.
- **List any confirmed skill that helps** (`verified: true`), whether it was used at work, in coursework, a lab or a
  project. Listing it doesn't claim advanced or independent use.
- **Never label a skill** beginner, limited, weak or assisted, and never use percentages or skill bars. Levels and
  development areas stay internal.
- **Show exposure through context:** a coursework, lab or project description. Keep academic skills visibly separate
  from work experience, and never imply professional or production use of something learned academically.
- **Write confidently** about accomplishments and transferable strengths. Don't volunteer shortcomings.
- **Leave out** anything with `verified: false` and everything in `background.do_not_claim`.

## Cover letter
- Write one when `application.cover_letter.when` says to: `always`, `strong_matches` for strong verdicts, or `when_required` if the posting asks.
- Default structure, within `length_words`:
  1. why this role and company (specific to them, from your research)
  2. two pieces of evidence from verified facts
  3. a brief close with availability
- Follow `writing_style`. Never mention `private_topics`. No generic praise of the company.
- Same output location and the same `draft-check` step as the resume.

## Application question answers
- Use `application.standard_answers` for the common questions.
- For essay questions, draft answers from verified facts and mark them **DRAFT, needs the user's review**.
- Never answer a question with a claim that isn't supported by the profile. Flag it instead.
