# Integrations

The engine itself needs **no credentials**. Its only network calls are GET requests to public job-board APIs that employers publish for their own career pages. Everything else comes through tools in your Claude environment.

| Integration | Used for | How to enable | Required? |
|---|---|---|---|
| Public ATS APIs: Greenhouse, Lever, Ashby, SmartRecruiters | Discovery (`jsa discover`) | Add sources to `search.sources` | Built in |
| Claude web search / web fetch | Open-web discovery, company research | Available in most Claude environments | Recommended |
| Browser: Claude in Chrome, or the desktop app's built-in browser | Reading JavaScript-only career pages; prefilling forms (needs file upload, which Chrome provides) | Install and connect the extension; set `permissions.may_use_browser` / `may_fill_forms` | Optional |
| Email connector (Gmail, Outlook) | `inbox-check` status updates (read-only) | Connect it in your Claude app; set `permissions.may_read_email: true` and `automation.integrations.email` | Optional |
| Calendar connector | Interview times in prep briefs | Connect it in your Claude app | Optional |
| Document tools (docx / Google Docs) | Formatted resumes and cover letters | Office skills or a Docs connector; else markdown | Optional |
| Notifications | Alerts from scheduled runs | Claude app notification settings | Optional |

## Secrets
- **No credentials in this repository or in profiles.** Connectors authenticate inside the Claude app.
- **Future API-based integrations:** if you add one (e.g. a paid job-data API), read its key from an environment variable. Document it in `configuration/integrations.example.yaml` and in `.env.example`, which list variable **names** only.
- **`.gitignore`** excludes `.env`, `*.local.yaml` and any `users/` data folder, in case you keep `JSA_HOME` inside a repository.

## LinkedIn and other login-walled boards
The agent never scrapes or automates LinkedIn, Indeed or similar sites. `jsa search-links` builds search URLs for you to open; paste anything interesting back and the agent takes it from there.

## Large-employer portals
Workday, iCIMS, Taleo, SuccessFactors, Phenom, Eightfold, Radancy and similar systems often need an account or block automated clients.
- **Add them as `career_page` sources.** Claude checks them with web fetch or the browser when possible.
- **Never create accounts.** Account-walled applications are marked `needs-user`.
