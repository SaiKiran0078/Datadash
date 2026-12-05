# DataDash 6.0.22 — Business-question persistence and report delivery

## Fixed
- Business questions are saved per dataset in browser local storage, so navigating away and returning or refreshing no longer clears the draft question list.
- The Deliver stage now loads saved reports when entered directly, including after a dashboard navigation restores the last workflow stage.
- Saved report responses expose the question list derived from persisted question-answer findings.
- Added an explicit **Add Q&A to report** action beside each analyzed business question. It adds the exact question and its computed answer to the report draft; saving the report persists it for HTML/PDF export.
- Strengthened the automated analyst API regression test to verify exact submitted question wording and corresponding answers survive report retrieval.

## Verification
- Backend: 160 tests passed.
- Frontend: 41 tests passed.
- Production build could not be verified in this environment because Vite dependencies were not installed; `npm ci` did not complete within the available execution window.
