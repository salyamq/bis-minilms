# AI usage for MiniLMS

The product idea, the requirements, and the design decisions are our team's: we chose the features, the 15-week grading rules, the KBTU-style layout, the fonts, and what to change after each review. We used AI assistants as helpers to implement and improve parts of the code, to suggest tests, and to look for errors. Every change was reviewed by a team member before it was merged.

### Entry 1: Search and the manager admin panel

- **Tool:** OpenAI Codex
- **Prompt:** Draft a Django search over news, assignments, video lessons, and course materials, and a manager-only admin panel with a certificate review queue.
- **Result:** A search view and a panel view with querysets and templates.
- **Checked by:** Ran the Django tests for cross-course access (`test_search_only_returns_visible_news_and_course_content`, `test_admin_panel_is_manager_only_and_review_updates_queue`) and opened both pages as a student, teacher, and manager.
- **Changed/rejected:** We made search reuse the course and news permission rules instead of the AI's unfiltered querysets, and restricted the panel to the `Manager` role.

### Entry 2: Test scenarios and the test report

- **Tool:** OpenAI Codex
- **Prompt:** Suggest acceptance test scenarios for video locking, assignment reviews, and file privacy, and a table layout for the test report.
- **Result:** A list of scenarios and a draft report structure.
- **Checked by:** Wrote and ran the tests ourselves against PostgreSQL and compared every report row with the real test output in `docs/test-results.txt`.
- **Changed/rejected:** Removed scenarios that duplicated existing tests and rewrote the expected results to match the actual HTTP status codes.

### Entry 3: 15-week grading

- **Tool:** Claude
- **Prompt:** We described our grading rules (15 weekly lessons, week 8 midterm, week 15 endterm, equal whole-number points for the other weeks) and asked for help implementing them in the models, views, and migration.
- **Result:** `Lesson.kind`, migration `0009_fifteen_week_grading`, grading limits in `academics.py`, and updated grade pages.
- **Checked by:** Read the diff, ran `makemigrations --check`, `migrate`, and `manage.py test --noinput`, and graded a weekly lesson and the midterm as `teacher`.
- **Changed/rejected:** We decided to keep midterm and endterm scores on the enrollment as one source of truth, and kept assignments and videos in the 100-point plan.

### Entry 4: Interface improvements

- **Tool:** Claude
- **Prompt:** We gave screenshots of the changes we wanted (navy day/night theme, KZ Unbounded font, tabbed profile, search in the dashboard, GPA trend by semester) and asked for help with the CSS and templates.
- **Result:** Updated styles, templates, and Kazakh and Russian translations for the new text.
- **Checked by:** Compared light and dark pages with our screenshots at desktop and mobile width and ran the Chrome browser tests.
- **Changed/rejected:** We removed the decorative cards from the welcome page and the Day/Night preview from Settings, and asked for a GPA point per semester instead of per week.

### Entry 5: Tests and error checking

- **Tool:** Claude
- **Prompt:** Review our changes for errors, update the tests for the new behaviour, and apply the grader's feedback (no hard-coded passwords, Features table, start script for Windows).
- **Result:** Updated tests with `TEST_PASSWORD = token_urlsafe(12)`, fixes for issues found in review, and `start.ps1`.
- **Checked by:** Ran the full test suite and the grader's `git grep` secret check (empty result), and started the app on Windows with `start.ps1`.
- **Changed/rejected:** Kept `.env.example` with empty values only; real values are generated locally by `seed/configure_demo.py`.
