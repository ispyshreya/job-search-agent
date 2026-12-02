# Integrations

The engine needs **no credentials** unless you turn on job-alert email. The only network calls it may make are listed in [safety.md](safety.md#data-handling). Everything else comes through tools in your Claude environment.

| Integration | Used for | How to enable | Required? |
|---|---|---|---|
| Public ATS APIs: Greenhouse, Lever, Ashby, SmartRecruiters; Workday job listings | Discovery (`jsa discover`) | Add sources to `search.sources`, or `jsa companies seed` | Built in |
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

## Job boards
```bash
python jsa.py companies seed             # add the shipped list of verified employer boards to your registry
python jsa.py discover                   # profile sources plus registry boards (profile must be approved)
python jsa.py companies                  # employers seen, boards, applications, interviews
```
Workday jobs come from the listing search only: title, location and date, with no description, so their
employment type, years and remote eligibility are usually unknown. Open a posting before relying on its score.
Workday limits request rates, and the engine stays inside them:
- one request at a time, at least 5 seconds apart, at most 30 per run (the least recently read boards go first)
- successful listings are reused for 12 hours
- `jsa discover --cached` re-scores the last postings read, with no requests at all
- `Retry-After` is honoured; a long wait or a second rate limit suspends Workday for an hour, doubling on each
  repeat up to a day. Suspensions are remembered between runs and are never worked around.

## Job-alert email (optional)
Everything else works without it. It is **off** until you do all of the steps below.

### Without mailbox access
Save alert messages as `.eml` files (in Gmail: open the message, then the menu, then **Download message**) into a
folder outside the repository:
```bash
python jsa.py alerts import <folder>     # offline; adds job links to the review queue
python jsa.py review list                # what needs you
python jsa.py review resolve             # follow non-board links to employer postings (see safety.md)
```

### Read-only mailbox access
A Gmail app password opens the **whole account, including sending**. This program only reads
(`EXAMINE`, `BODY.PEEK`), but Google does not enforce that. A mailbox used only for job alerts limits the risk.

0. Recommended: in Gmail, create a label named `Job Alerts` (Settings → Labels), keep **Show in IMAP** ticked,
   and add a filter that applies it to mail from your job-alert senders. Set
   `search.email_alerts.folder: Job Alerts` so only that label is read.
1. In the Google account, turn on 2-Step Verification, then create an app password at
   <https://myaccount.google.com/apppasswords>. Don't paste it into chat, a file or a command.
2. Install credential-store support: `python -m pip install -e ".[email]"`
3. In your profile, set `search.email_alerts: {enabled: true, address: <the mailbox>}` and
   `permissions.may_read_email: true`, then run `python jsa.py profile approve`.
4. Run this **yourself in a terminal**. The password is typed at a hidden prompt and stored in Windows Credential
   Manager (or your system's equivalent):
   ```bash
   python jsa.py email setup
   python jsa.py email status               # shows what is still needed, never the password
   python jsa.py email fetch --days 7
   python jsa.py review resolve             # follow non-board links
   python jsa.py review summary             # resolved, unresolved, duplicates, errors (counts only)
   ```

For one PowerShell session without storing it:
```powershell
$env:JSA_IMAP_PASSWORD = Read-Host "Gmail app password" -MaskInput
```
Don't use `setx`, a `.env` file or a command-line argument: each leaves the password readable on disk or in
history. To stop: `python jsa.py email forget`, set `enabled: false`, and revoke the app password in Google.

Only messages from LinkedIn, Indeed, ZipRecruiter and Dice domains are downloaded, and messages whose subject
is about passwords or sign-in codes are skipped. Other mail from those domains, such as a LinkedIn message
notice, can be included. Links are stored locally and may contain tracking tokens that identify you.

## LinkedIn and other login-walled boards
The agent never scrapes or automates LinkedIn, Indeed or similar sites. `jsa search-links` builds search URLs for you to open; paste anything interesting back and the agent takes it from there.

## Large-employer portals
Workday, iCIMS, Taleo, SuccessFactors, Phenom, Eightfold, Radancy and similar systems often need an account or block automated clients.
- **Add them as `career_page` sources.** Claude checks them with web fetch or the browser when possible.
- **Never create accounts.** Account-walled applications are marked `needs-user`.
