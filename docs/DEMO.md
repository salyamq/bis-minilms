# End-term demo and verification

## Run the demo

From a fresh checkout, run `./start.sh` (Windows: `powershell -ExecutionPolicy Bypass -File .\start.ps1`) and open `http://127.0.0.1:8000`. Log in as `student`, `teacher`, or `manager`. The password for newly seeded accounts is the generated `MINILMS_DEMO_PASSWORD` value in your local `.env`.

| Component | Steps in the demo | Evidence |
| --- | --- | --- |
| Five or more functions | As `student`: dashboard GPA trend and semester points, My journal (choose a week), Transcript, Check-in. As `teacher`: Attendance → choose week 14 → mark and save; Grades → week 8 (midterm, up to 20 points) and a weekly lesson (up to 2 points); Final course grades. Open the timetable and room availability, a seeded assignment, and upload a synthetic certificate in Profile → Fluorography. | [Student dashboard](screenshots/student-progress.png), [academic views](../src/attendance/views.py), [learning views](../src/attendance/learning.py) |
| Multi-language | On the Dashboard, search `SQL`, then switch from English to Russian and Kazakh in the header. The page and navigation labels change while the query remains visible. | [Kazakh search](screenshots/kazakh-search.png), [Russian catalog](../src/locale/ru/LC_MESSAGES/django.po), [Kazakh catalog](../src/locale/kk/LC_MESSAGES/django.po) |
| Search | On the Dashboard, hover the ⓘ icon next to Search, search `SQL`, and open the matching video. Publish an announcement as a manager and search for it as a student. | [Search results](screenshots/search.png), [search view](../src/attendance/search.py) |
| Admin panel | Sign in as `manager`, open the pending queue, review a synthetic certificate, and accept it. The student can see the decision in Profile. | [Admin panel](screenshots/admin-panel.png), [panel and review views](../src/attendance/campus.py) |

## Verification before the defense

Run these on the machine you will present from and keep the output:

1. `./start.sh` or `start.ps1` from a clean clone: migrations apply (including `0009_fifteen_week_grading`) and the demo is seeded with 15 weekly lessons per course.
2. `POSTGRES_PORT=55432 .venv/bin/python manage.py makemigrations --check --dry-run` prints "No changes detected".
3. `POSTGRES_PORT=55432 .venv/bin/python manage.py test --noinput` passes. Save the output to `docs/test-results.txt`.
4. `git grep -nEi '(password|secret|token|api_key)[a-z_]*\s*[:=]\s*["'][^"']+["']' -- . ':!.env.example'` prints nothing.
5. Walk through the table above in Chrome in English, Russian, and Kazakh, in the day and night themes, and record the 2–3 minute backup video.

Browser screenshots use synthetic demo records and a synthetic certificate. The generated `.env`, database, and uploaded media stay outside the repository.
