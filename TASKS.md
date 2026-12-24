# TASKS.md — koala build-out

Source of truth for behavior: CLAUDE.md (product, schema, solver) and DESIGN.md (UI).
If a task conflicts with either, stop and report. Do not guess.

## Rules for every agent

- Never push to or merge into `main`. `main` auto-deploys to production.
  One branch (`agent/<task-id>-<slug>`) and one PR per task.
- Do not touch the Supabase dashboard, auth settings, GitHub secrets, or any
  account. Never print or log secrets or `.env` contents.
- Do not write to Supabase catalog tables. Tests may read them. Tests may create
  and delete their own test users (after T0, their emails are unique per run).
- Do not edit CLAUDE.md or DESIGN.md in a task branch. Put proposed doc changes
  under "Docs notes" in the PR description. docs-sync applies them after merge.
- Claims need evidence. Paste the command and its result summary. List anything
  you could not verify.
- Failures stay visible. No silent try/except fallbacks, no swallowed errors.
- Stay in scope. Put extras you noticed under "Out-of-scope notes" in the PR.

## Order of work

1. T0, alone. A human merges it.
2. T1, T2, T3 in parallel (one worktree each). Each gets a fresh reviewer.
3. A human merges the PRs. CI must be green.
4. T4 (docs-sync), alone, after all wave-1 PRs are merged.
5. T5, alone, after T4. Same flow as T1: own worktree, draft PR, reviewer before ready.

---

## T0 — Test isolation and repo hygiene (serial, first)

Parallel agents would collide on the integration test's fixed test-user email
(the pre-cleanup deletes the other run's user mid-test).

- In `backend/tests/test_integration.py`, make the test user's email unique per
  run: same domain as today, random suffix on the local part. Teardown deletes
  only the user that run created.
- Before creating a user, sweep only test-prefixed users older than 1 hour.
  Never delete by exact fixed email.
- Add `.agent-reports/` to `.gitignore`.
- Confirm `.github/workflows/ci.yml` runs on `pull_request` to `main`. Add it if not.

Acceptance: two concurrent local runs of the integration test both pass; after
both finish, zero test users remain (list via the Auth Admin API and paste the count).

## T1 — Re-hydrate onboarding steps on Back navigation

Problem: Back navigates correctly but each step starts empty. Data is saved
server-side; the UI doesn't show it.

- First verify whether GET endpoints exist for the student's declared programs
  and course progress. Build them if missing (contract tests, same style as
  `test_students_endpoints.py`).
- Each onboarding step prefills from server state on mount: selected program
  chips (including the auto-added required minor), class standing and term, and
  course Done/In progress tags.
- Use a loading state while fetching (DESIGN.md skeleton rules), never a flash
  of empty state, and keep loading distinct from error.

Acceptance: forward, Back, forward preserves all selections on all three steps,
verified with a real test user (paste evidence). `pytest`, `ruff`, `npm run build`,
and lint are clean.

## T2 — `db/import_catalog.py` (+ one authorized schema change)

Implement per CLAUDE.md "Manual dataset import format". Decisions below are
pre-filled; the human may veto before launch.

- `days`: concatenated letters `M T W R F S U` (R = Thursday, U = Sunday),
  e.g. `MWF`, `TR`. Reject anything else.
- Times: 24-hour `HH:MM`, `end_time` must be after `start_time`.
- Terms: exactly like `Fall 2026`.
- `offering_frequency`: schema values `every_semester`, `annual`, `biennial`.
- Re-runs are idempotent: upsert `programs` (name, type) and `courses` (code);
  insert-if-missing for `prerequisites` and `degree_requirements`; upsert
  `sections` on (course, term, section_label) and replace that section's
  `section_meetings` wholesale.
- **Authorized schema change:** add nullable `sections.section_label` and a
  partial unique index on `(course_id, term, section_label)` where
  `section_label is not null`. Ship `migration_005_section_label.sql` and update
  `schema.sql`. Do NOT apply it to Supabase. The human applies it.
- Two-phase: resolve every natural-key reference first, collect all failures,
  write nothing if any exist, otherwise write everything in one transaction.
  Hard failures with row context: unmatched reference, self-reference, duplicate
  code with conflicting credit hours, bad day letters, bad time range, unknown
  category or frequency. Exit non-zero with the full problem list.
- `--dry-run` runs phase one only.
- Fixtures in `db/fixtures/` must include a multi-meeting section, a
  required-minor relationship, and a prerequisite fan-in.

Tests: validation-phase tests are pure Python. Test the write phase and the
all-or-nothing rollback on a throwaway local Postgres container with a stub
`auth` schema, never on Supabase. If that is infeasible, say so and test phase
one only.

Acceptance: every failure mode has a test, the rollback test proves nothing was
written, and the script was never run against Supabase.

## T3 — Empty and error states (frontend only)

- Add-course modal with no addable courses: "This semester's already full — nothing left to add."
- Dashboard before any plan exists, a semester with zero courses, and an
  infeasible plan (16-semester cap hit) each get a calm, specific message and a
  next step, in DESIGN.md copy voice.
- Keep loading and error states distinct.

Acceptance: screenshot evidence of each state, explicit text colors (DESIGN.md
rule), build and lint clean. CSS goes in clearly labeled blocks. Expect a
trivial `index.css` conflict with T1; the later PR rebases.

## T4 — docs-sync (serial, last)

Run the docs-sync agent after all wave-1 PRs are merged. It updates CLAUDE.md and
DESIGN.md to match the code, including: routing and protected routes, loading
skeletons, route transitions, the tutorial overlay, the onboarding step
indicator, notifications and the charts dashboard (document what exists, flag
what doesn't), `GET /schedule/me/plan`, `/projection`, `/addable`,
`section_label`, how to run the importer, and removal of the stale Back-button
"known limitation" note if T1 merged. Output is one PR.

## T5 — Onboarding survives a session refresh (follow-up, after T4)

Found by the T1 reviewer: `OnboardingContext.tsx` resets `onboardingComplete` to
null and refetches whenever the `session` object changes, and `SessionContext.tsx`
sets a new session object on every auth event (token refresh, late
`INITIAL_SESSION`). `RequireSession` then unmounts `<Onboarding>`, which resets
the step to 1 and discards unsaved step-3 tags.

- Find why a token refresh unmounts or remounts onboarding. Fix the cause, not
  the symptom. Onboarding state (current step, unsaved step-3 tags) must survive
  a session refresh.
- Fix `OnboardingProvider` failing open to "onboarding complete" when the profile
  fetch errors. It must show a retryable error (distinct from loading, per
  DESIGN.md), never silently let the user through.
- Add a test that simulates a session refresh mid-step-3 and asserts selections
  persist. Commit it if the repo's tooling can run it in CI; otherwise say why not.
- Do not edit CLAUDE.md or DESIGN.md. Put doc changes under "Docs notes" in the PR.

Acceptance: the reviewer reproduces the old bug on `main` and shows it gone on
the branch, with evidence. The bug showed up once in three runs, so the repro
runs at least 5 times on each side, and the PR reports the counts. `pytest`,
`ruff`, `npm run build` and lint are clean.

---

## Human-only (agents must not do these)

1. `gh auth login` on the dev machine, and branch protection on `main`
   (require PR and passing CI).
2. Custom SMTP in Supabase. Pick a provider that can send to any address
   without domain verification, or recruiters can't receive verification codes.
3. Confirm the `@oru.edu` auth hook is enabled; test with a non-ORU address.
4. Credit rules: your registration screen shows a max of 18.5, the spec says 18.
   `courses.credit_hours` is an integer, so a 0.5-credit course fails the import.
   Decide whether to move to decimal credits before real data is imported.
5. Compile the real CSVs, apply `migration_005`, and run the importer on real data.
6. Review and merge every PR.
