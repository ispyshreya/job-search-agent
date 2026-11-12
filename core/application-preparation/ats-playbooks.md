# ATS form-filling playbooks

These are field notes for prefilling applications in a browser. They apply only when `permissions.may_fill_forms` is true and a browser tool is available. The agent never presses the final Submit.

ATS front-ends change often. Treat these as hints, and confirm by looking at the page.

## General
- **Attach the resume first.** Resume parsers often overwrite or clear fields like location, and sometimes create bogus education or employment entries. After the upload finishes, review what the parser added and fix or delete any junk entries.
- **Upload with a real file tool.** Use the browser tool's file-upload capability. Some built-in browser panes cannot attach files; use a full browser extension for those.
- **Custom dropdowns** (React and similar) often ignore programmatic value changes. Open them with a real click, then pick the option by clicking it, or with keyboard navigation (type to filter, then Enter).
- **Work in small batches.** Browsers discard background tabs to save memory, which wipes form state. Keep about 10 tabs at a time and have the user submit as you go.
- **Final sweep.** Before you say a form is ready, check every field, required or optional, and list anything left blank and why.

## Greenhouse
- **Single-selects** are react-select comboboxes. Click the control, then choose from the listbox it opens. If the option isn't found, the menu stays open, so press Escape before moving on.
- **Multi-selects** (e.g. "which of these apply") stay open after each pick. Close them before answering the next question.
- **EEO fields** sit in a separate section at the bottom.

## Lever
- **Attach the resume before setting "Current location".** The resume parse clears it.
- **The location field** is an autocomplete. Type, wait for suggestions, then click one.

## Ashby
- **The file input is hidden.** Find the input inside the specific "Resume" field container, not the first or last file input on the page. Portfolio and cover-letter inputs look identical.
- **Yes/No questions** are button pairs. Click the button itself.

## Workable
- **Expect a cookie banner.** Decline non-essential cookies.
- **Education and experience** are added with "+ Add" followed by an inline "Save/Update" button. Unsaved entries are lost.
- **Date pickers** may block future dates. Enter an expected graduation date as text if the field allows, or note it for the user.

## JazzHR (applytojob.com)
- Standard HTML fields with predictable ids. Usually easy.

## Breezy
- **The resume parser** creates experience and education entries automatically. Review them and delete the duplicates or nonsense entries.

## Rippling
- **Radio buttons** may only respond to real clicks on their visible labels.
- **The SMS / text-message consent radio** should be "No" unless the user approved it.

## Paylocity
- **Dropdowns** are custom elements. Use keyboard selection (focus, Home/End/arrow keys, Enter).
- **The State field** can silently reset. Re-check it, along with Address line 1, before handing off. Pressing Escape on an address autocomplete can clear neighboring fields.
- **EEO lists:** select "I do not wish to answer" (or similar) explicitly, per the profile's demographic setting.

## Paycom, ADP Workforce Now, UKG, Dayforce, iCIMS, Workday, Taleo, SuccessFactors
- These usually need an account, an emailed one-time code, or both. **Stop. Never create accounts.** Set the tracker row to `needs-user` with the note "needs account".
- **Once the user has signed in themselves,** the agent may prefill the remaining fields if permitted. ADP uses shadow DOM, so coordinate-based clicks may be needed.

## Regional / employer portals
- Some large employers run their own portals with selectize or similar widgets. Look for the widget's own API on the element (e.g. a `.selectize` handle) rather than setting the raw input value.
