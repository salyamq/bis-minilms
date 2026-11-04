# MiniLMS

A small local attendance app built with Django and PostgreSQL. Teachers record attendance manually or open a timed check-in window. Students can check themselves in during that window and see only their own attendance history.

The interface is in English. Attendance, check-in, grade entry, and journals each have their own page, accessible from the main navigation. Course and lesson selectors preserve context when switching between teacher tools. Layouts support desktop and mobile. All styles, icons, and scripts are local; the app does not depend on external services.

## Quick start on this Mac

Requires Python 3.10+ and PostgreSQL 14+.

```sh
cd /Users/salimtohtobaev/PycharmProjects/mini-lms
./start.sh
```

Open **http://127.0.0.1:8000**. The first launch installs dependencies, creates an isolated local database, applies migrations, and adds demo data. Later launches preserve existing attendance and passwords.

| Role | Username | Password for new demo accounts |
| --- | --- | --- |
| Teacher | `teacher` | `demo12345` |
| Student | `student` | `demo12345` |
| Other students | `student2`, `student3`, `student4` | `demo12345` |

Stop the website with `Ctrl+C`. PostgreSQL keeps running. To stop the database:

```sh
pg_ctl -D "$PWD/.postgres/data" stop
```

`start.sh` uses a private PostgreSQL cluster in `.postgres/` on port **55432**, bound to localhost with trust authentication. This configuration is intended for a local classroom demo. It does not change other PostgreSQL databases. Keep `.postgres/` to preserve your data.

## Timed student check-in

1. Sign in as `teacher` and open **Check-in** in the main menu. Choose the course and lesson at the top of the page.
2. Enter a duration of **1–240 minutes**.
3. Leave **Start time** empty to open immediately, or choose a date and time to schedule the window. Times use **Asia/Almaty (UTC+5)**.
4. Click **Open check-in**. A countdown shows when the window opens or closes. **Close check-in** ends it early; **Cancel window** cancels a scheduled window.
5. Sign in as an actively enrolled student in another browser. The window appears on the separate **Check-in** page. Click **Mark as present** while it is open to record **Present**.

The student Check-in page refreshes automatically every 20 seconds and when a displayed countdown ends. The server checks its own time on every submission: the opening time is inclusive and the closing time is exclusive. No background scheduler is needed. Reloading or restarting the app preserves the configured window in PostgreSQL.

A student can check in only for their own active enrollment. Repeated submissions create no duplicates. A check-in never replaces an existing teacher mark. Teachers can still edit or clear marks manually. Closing a window preserves recorded attendance, and students who do not check in remain **Unmarked** rather than becoming absent automatically.

Refresh the teacher roster to see new check-ins. If attendance changes while a teacher edits an older form, saving that form shows the latest records with a conflict message so new check-ins are not silently erased.

## Student and course journals

Open **My journal** as a student to see your own grades and attendance by course. Switch courses using the selector at the top. The journal shows each lesson's date, topic, attendance status, and score, plus an average of recorded scores. Ungraded lessons are excluded from the average; a score of zero is included.

Open **Journal** as a teacher for a table of your course's students and lessons. Select a student's name for their individual journal. Only the teacher assigned to the course can view its student journals or edit grades. Historical records for completed and withdrawn enrollments remain visible.

Open **Grades** in the main menu, then select the course and lesson to enter scores. The journal is read-only; attendance editing and check-in management are on their own pages. Scores are whole numbers from **0 to 100**. Use **Save grades** to save them, or leave a score blank to remove it. Only active enrollments can be graded. Grades and attendance save independently. Unsaved forms trigger a warning when leaving or submitting another form; stale grade submissions are rejected so they cannot overwrite newer scores.

For an existing installation, run `POSTGRES_PORT=55432 .venv/bin/python manage.py migrate` before opening the journal (or start with `./start.sh`, which applies migrations automatically). Existing attendance and accounts are preserved; grades start empty.

## Manual attendance

Open **Attendance**, choose the course and lesson, then select **Present**, **Late**, **Absent**, or **Unmarked** for each student and click **Save attendance**. Counts reflect saved records. **Unmarked** removes the attendance record and is not counted as an absence.

The demo includes two courses, four students, and three lessons per course. Dates are fixed for repeatable demonstrations. The lesson on November 2, 2026 starts unmarked. Accounts are provided in advance; there is no public registration.

## Alternative startup with Docker

Requires Docker Desktop. This option uses PostgreSQL port **5432**.

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
docker compose up -d --wait
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

Stop the database with `docker compose stop`. Avoid `down -v` if you want to retain your data.

## Structure and data integrity

The seven domain tables are `teachers`, `students`, `courses`, `enrollments`, `lessons`, `attendance_records`, and `grades`. Teacher and student profiles link to Django users, which store usernames and password hashes. Django also manages authentication and session tables. Grades are unique per enrollment/lesson, and the database constrains scores to 0–100. Grade saves lock the lesson and active enrollments and validate the entire roster before writing.

Lessons store optional check-in opening and closing timestamps. A database constraint requires both timestamps to be present or both absent, and the closing time must be later than the opening time. Student/course and enrollment/lesson pairs are unique. Enrollment and attendance statuses are constrained in PostgreSQL.

Manual saves, check-ins, and window changes lock the lesson row within a transaction. Teacher routes check course ownership. Student check-ins check active enrollment, window times, and existing attendance on the server. Incomplete rosters, unexpected enrollments, and invalid statuses are rejected without partial writes. All mutations require POST and CSRF protection.

The application validates that an attendance record or grade's enrollment and lesson belong to the same course. Direct SQL and `bulk_create` bypass this application validation; use the website or model save methods to create records.

Migrations translate only known demo text to English while preserving customized content, marks, and passwords. Seeding is repeatable and preserves existing records.

Main files:

- `attendance/models.py`: database models and window state.
- `attendance/forms.py`: start-time and duration validation.
- `attendance/views.py`: permissions, check-ins, and manual saves.
- `templates/`: teacher, student, sign-in, and error screens.
- `static/style.css`, `static/app.js`: styling, countdowns, and refresh behavior.

## Checks and PyCharm

Use `.venv/bin/python` as the project interpreter. When using the database started by `start.sh`, set the port:

```sh
export POSTGRES_PORT=55432
.venv/bin/python manage.py migrate
.venv/bin/python manage.py check
.venv/bin/python manage.py test
```

Tests use the separate PostgreSQL database `test_mini_lms`; demo records are not modified. Coverage includes window scheduling, deadline boundaries, cancellation, duplicate check-ins, course ownership, inactive enrollments, existing teacher marks, stale roster protection, CSRF, and transactional manual saves.

For a PyCharm run configuration, add `POSTGRES_PORT=55432` if the database was started with `start.sh`. To create accounts, use `manage.py shell` with Django `User` and the `Teacher`/`Student` models. Set passwords through `User.objects.create_user(...)` or `set_password(...)`.
