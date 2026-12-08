# MiniLMS

**BIS** · Thursday, 16:00–19:00 · **Team 8**

| Student ID | GitHub username | My contribution |
| --- | --- | --- |
| 24B070520 | `salyamq` | Attendance, check-in, journals, semester progress, and end-term integration. |
| 24B031764 | `Zhabykbay-Batyrkhan` | Django and Chrome tests and the testing report. |
| 24B032026 | `Serikova-Shugyla` | Student and manager fluorography pages. |
| 24B032163 | `kulmuratovva` | News, campus forms, and protected file handling. |
| 24B031757 | `Rauan-07` | Campus data models, the migration, and the manager role and demo setup. |

A local learning management app built with Django and PostgreSQL for three roles: students, teachers, and campus managers. Every course has **15 weekly lessons**: week 8 is the **midterm** and week 15 the **endterm**. Teachers take attendance, open a timed check-in, and grade each week; students follow their points and a **GPA trend across semesters**; managers publish news and review fluorography certificates.

The interface supports English, Kazakh, and Russian, and a navy day/night theme. Headings use the KZ Unbounded font (bundled in `src/static/fonts`). Our own details: the **qoshqar muiz** (ram's horn) Kazakh ornament in the logo, dashboard and welcome page; a **15-segment semester strip** that shows the current week and the midterm and endterm weeks; and a greeting that follows the time of day. Layouts support desktop and mobile.

## Quick start

Requires Python 3.10+ and PostgreSQL 14+.

```sh
git clone https://github.com/salyamq/bis-minilms.git
cd bis-minilms
./start.sh
```

On Windows (PowerShell, with the PostgreSQL `bin` folder in `PATH`):

```powershell
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

Open **http://127.0.0.1:8000**. The first launch installs dependencies, creates a local `.env` with generated values, creates an isolated PostgreSQL cluster, applies migrations, and seeds the demo. Later launches preserve existing records and login passwords.

| Role | Username |
| --- | --- |
| Teacher | `teacher` |
| Student | `student` |
| Manager | `manager` |

New demo accounts use the `MINILMS_DEMO_PASSWORD` value in your locally generated `.env`. Additional student profiles are `student2`, `student3`, and `student4`.

## Features

| # | Feature | Who | Where to find it |
| --- | --- | --- | --- |
| 1 | Sign-in and role-based workspaces | All roles | `/login/`, then **Dashboard** |
| 2 | Search across news, assignments, video lessons, and course materials | All roles (managers: news) | **Dashboard → Search** (hover the ⓘ icon for help) |
| 3 | 15-week course calendar with weekly timetable and free-room finder | Students, teachers | **Schedule**, **Schedule → Room availability** |
| 4 | Attendance by lesson: the teacher chooses the week, then marks Present, Late, Absent, or Unmarked | Teachers | **Attendance** |
| 5 | Timed self check-in window with a live countdown | Teachers open it, students mark themselves | **Check-in** |
| 6 | Weekly lesson points, midterm (week 8), and endterm (week 15) | Teachers | **Grades**, **Grades → Final course grades** |
| 7 | Journal and transcript with a credit-weighted **GPA trend by semester** | Students (own), teachers (their courses) | **Journal**, **Transcript**, **Dashboard** |
| 8 | Video lessons with tests that unlock the next video at 50% | Students, teachers | **Video lessons** |
| 9 | Assignments with files, late labels, reviews, and in-app notifications | Students, teachers | **Assignments**, **Dashboard** |
| 10 | Admin panel: fluorography review queue (CRUD) and news publishing, protected by role | Managers | **Admin panel**, **Fluorography**, **News** |

Every page is translated into English, Kazakh, and Russian (language menu in the top bar) and has a day/night theme switch. The profile page has tabs for information, personal data, fluorography, and submission history; **Change password** opens **Settings**.

## End-term demo

| Component | Status | What to show |
| --- | --- | --- |
| Functions | Works | The 10 features above: timetable, attendance by week, check-in, weekly grades, midterm/endterm, GPA trend, videos, assignments, fluorography, news. |
| Multi-language | Works | Switch between English, Russian, and Kazakh in the header. |
| Search | Works | On the **Dashboard**, search `Databases` or `SQL`. Results include accessible video lessons, assignments, course materials, and news. |
| Admin panel | Works | Sign in as `manager`, open **Admin panel**, review a pending certificate, and use **Publish news**. A student who opens `/admin/` gets "Access denied". |

See the [project analysis and diagrams](docs/ENDTERM.md), [demo walkthrough](docs/DEMO.md), and [AI usage](AI_USAGE.md).

Stop the website with `Ctrl+C`. PostgreSQL keeps running. To stop the database:

```sh
pg_ctl -D "$PWD/.postgres/data" stop
```

`start.sh` and `start.ps1` use a private PostgreSQL cluster in `.postgres/` on port **55432**, bound to localhost with trust authentication. This configuration is intended for a local classroom demo. It does not change other PostgreSQL databases. Keep `.postgres/` to preserve your data. Set `MINILMS_POSTGRES_PORT` or `MINILMS_HTTP_PORT` to use other ports.

## 15-week courses and points

- The semester starts on Monday **7 September 2026** (`MINILMS_SEMESTER_START` in `.env` changes it). Each demo course has one lesson a week: Information Systems on Tuesdays at 10:00 (room 302), Databases on Thursdays at 11:00 (room 204). The top bar shows the current academic week.
- Week 8 is the **midterm** and week 15 the **endterm**. Points entered on those lessons are saved as the student's midterm and endterm results, the same values shown under **Final course grades**.
- The other 13 weeks share the **weekly lesson** points equally, as a whole number per lesson. The suggested plan for a course with videos: weekly lessons 26 (13 × 2), midterm 20, endterm 30, assignments 14, videos 10 = 100. Without videos, assignments get 24. The plan form rejects a weekly total that does not split evenly.
- On a fresh database, the seed fills attendance and points for finished weeks so the journal, dashboard, and GPA trend show real numbers. Lessons from older demo layouts (two or three lessons a week) are replaced once; later launches keep every lesson, mark, and grade.

## News and fluorography

- Under **News**, teachers can post to active students in a course they teach. Managers can publish university-wide announcements or announcements for teachers. The feed displays the announcements each signed-in role can read.
- In **Profile → Fluorography**, students upload a PDF, JPEG, or PNG certificate up to 10 MB with the examination date. **Profile → Submission history** lists every certificate and decision. Managers use the **Admin panel** to open the review queue, accept certificates, or return them with a note.
- The optional demo manager is provisioned by `seed_demo --with-demo-manager`. For other installations, link a `Manager` profile to a dedicated Django user.

## Automated checks

Run the Django suite against PostgreSQL:

```sh
POSTGRES_PORT=55432 .venv/bin/python manage.py test --noinput
```

On Windows: `$env:POSTGRES_PORT="55432"; .venv\Scripts\python.exe manage.py test --noinput`.

Django creates a separate test database. Tests generate their passwords at run time with `secrets.token_urlsafe`, so no password is stored in the repository. To run the browser suite, install Playwright with `.venv/bin/python -m pip install playwright`, then run `POSTGRES_PORT=55432 .venv/bin/python manage.py test attendance.browser_tests --noinput`. The browser suite uses installed Google Chrome by default. Set `MINILMS_BROWSER_CHANNEL=chromium` to use Playwright's Chromium after installing it with `.venv/bin/python -m playwright install chromium`.

## Timed student check-in

1. Sign in as `teacher` and open **Check-in**. Choose the course, then the week in the **Lesson** menu.
2. Enter a duration of **1–240 minutes**.
3. Leave **Start time** empty to open immediately, or choose a date and time to schedule the window. Times use **Asia/Almaty (UTC+5)**.
4. Click **Open check-in**. A countdown shows when the window opens or closes. **Close check-in** ends it early; **Cancel window** cancels a scheduled window.
5. Sign in as an actively enrolled student in another browser. The window appears on the **Check-in** page. Click **Mark as present** while it is open to record **Present**.

The student Check-in page refreshes automatically every 20 seconds and when a displayed countdown ends. The server checks its own time on every submission: the opening time is inclusive and the closing time is exclusive. A student can check in only for their own active enrollment. Repeated submissions create no duplicates, and a check-in never replaces an existing teacher mark.

## Attendance, grades, and journals

- **Attendance** opens with the course selected and waits for the teacher to choose a lesson (week 1–15) or jump to a date. Lessons are no longer added by hand: all 15 weeks already exist. Select **Present**, **Late**, **Absent**, or **Unmarked** and click **Save attendance**. **Unmarked** clears the record and is not counted as absent.
- On a lesson page, the **Attendance / Check-in / Grades** switch opens the same lesson in the other tool.
- **Grades** shows the limit for the chosen lesson (for example "up to 2 points", or "up to 20" for the midterm). Scores are whole numbers. Leave a score blank to remove it. Stale forms are rejected so they cannot overwrite newer scores.
- **Journal** (teacher) shows a matrix of students and weeks; **My journal** (student) lists the 15 weeks with attendance and points. Choosing a lesson in the menu shows only that lesson; **All 15 weeks** shows them all.
- **Transcript** shows final scores when a course is complete. While a course is in progress it shows the current percentage, letter, and GPA calculated from the points recorded so far. The **GPA trend** has one point per semester; the last point (the current semester) is calculated from the points so far and pulses. The GPA uses the 4.00 scale and weights each course by its credits.
- The demo seed adds three finished semesters (Spring 2025, Fall 2025, Spring 2026) with completed courses and final scores for the demo students, so the trend has history. Completed courses do not appear as progress cards on the dashboard.
- The dashboard, video tests, journal, and transcript show an attendance warning at **30% or more** of marked lessons missed. The transcript assigns an F when absences exceed 30%.

## REST API

The API uses the same sign-in session as the website. Send the session cookie with requests and send the site's CSRF token in `X-CSRFToken` for updates.

| Method | Endpoint | Result |
| --- | --- | --- |
| GET | `/api/schedule/` | Schedule entries and their time zone |
| GET | `/api/rooms/?date=2026-11-24&time=10:30` | Room names and occupancy at the requested Almaty time |
| GET | `/api/grades/` | Weekly lesson grades visible to the signed-in user |
| GET | `/api/attendance/` | Attendance records visible to the signed-in user |
| PATCH | `/api/lessons/<lesson_id>/enrollments/<enrollment_id>/grade/` | Set a lesson grade with `{"score": 2}` |
| PATCH | `/api/lessons/<lesson_id>/enrollments/<enrollment_id>/attendance/` | Set attendance with `{"status": "Present"}` |

Only the teacher assigned to the course can update records for its active enrollments. A score must be a whole number from 0 to the lesson's limit; on the midterm and endterm lessons it is saved as the student's exam result. Attendance accepts `Present`, `Late`, or `Absent`. A `null` value clears the record. Invalid input returns HTTP 400 without changing the record.

## Alternative startup with Docker

Requires Docker Desktop. This option uses PostgreSQL port **5432**.

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python seed/configure_demo.py
docker compose up -d --wait
python manage.py migrate --noinput
python manage.py seed_demo --with-demo-manager
python manage.py seed_room_demo
python manage.py runserver
```

Stop the database with `docker compose stop`. Avoid `down -v` if you want to retain your data.

## Structure and data integrity

The academic records store teachers, students, courses, grading plans, enrollments, lessons, attendance, lesson grades, and schedules. Teacher and student profiles link to Django users, which store usernames and password hashes. A lesson's `kind` is `lesson`, `midterm`, or `endterm`. Weekly lesson grades are unique per enrollment and lesson; midterm and endterm scores are stored on the enrollment. The database requires the course grade limits to sum to 100, lesson kinds to be valid, and schedule end times to be after their start times.

Manual saves, check-ins, window changes, and API updates lock the lesson row within a transaction. Teacher routes check course ownership. Incomplete rosters, unexpected enrollments, and invalid statuses are rejected without partial writes. Mutations require CSRF protection. Passwords are stored only as Django password hashes, and uploaded files are served through authenticated views.

Main files:

- `src/attendance/` contains Django models, views, migrations, tests, and seed commands. `academics.py` holds the grading rules, weeks, and the GPA trend.
- `src/templates/`, `src/static/`, and `src/locale/` contain views, styles, fonts, client scripts, and translations.
- `seed/` contains demo setup and the lecture catalog and clips.
- `docs/` contains the project analysis, diagrams, and demo evidence.

## Checks and PyCharm

Use `.venv/bin/python` (Windows: `.venv\Scripts\python.exe`) as the project interpreter. When using the database started by `start.sh` or `start.ps1`, set the port:

```sh
export POSTGRES_PORT=55432
.venv/bin/python manage.py migrate
.venv/bin/python manage.py check
.venv/bin/python manage.py test --noinput
```

Tests use the separate PostgreSQL database `test_mini_lms`; demo records are not modified.

## Learning workspace

The **Video lessons**, **Assignments**, **Course materials**, and **Settings** sections share the existing course permissions and navigation.

Video lessons are provided by the system, not uploaded by teachers. Students watch at least 90% of a video, then answer questions with four options and one correct answer. A score of **50% or higher** unlocks the next video in that course. Retakes preserve all attempts and never erase an earlier pass. Teachers can open a video to see each student's viewing status, latest test score, and whether any attempt passed.

Teachers create and edit assignments with instructions, attachments, and a deadline in Almaty time. Students submit text and/or files and may update their answer until it is reviewed. Late submissions are accepted and labelled. Teachers give a score from 0 to 100 and feedback; each review contributes its percentage of the assignment points in the grading plan.

Course materials provide a shared library for syllabi, presentations, and other resources. Maximum upload: **10 files per request, 25 MB each**. Allowed types: PDF, Office documents, TXT, CSV, ZIP, PNG, JPEG, and WebP. Files live in ignored `media/` and are served through authenticated views.

Profiles support name, email, group (students), bio, and a photo (PNG/JPEG/WebP, up to 5 MB). Settings include password changes, in-app notification switches, and the app version (0.3.0).

To provide actual course videos, prepare a JSON list next to your MP4 files and import it as an administrator:

```json
[
  {
    "lesson_id": 123,
    "title": "Introduction",
    "description": "First course video",
    "file": "introduction.mp4",
    "duration_seconds": 120,
    "questions": [
      {"text": "Question?", "options": ["A", "B", "C", "D"], "correct_option": 1}
    ]
  }
]
```

```sh
POSTGRES_PORT=55432 .venv/bin/python manage.py seed_learning --catalog /absolute/path/catalog.json
```

The command validates the catalog before inserting anything and skips lessons that already have a video.

## Release 0.3.0 changes

- 15 weekly lessons per course; midterm (week 8) and endterm (week 15) graded directly on those lessons; equal whole-number points for the other weeks (migration `0009_fifteen_week_grading`).
- Attendance, check-in, and grades no longer open a lesson automatically, and attendance no longer adds lessons by hand.
- Search moved into the Dashboard with a help tooltip; the old `/search/` address redirects there.
- Choosing a lesson in the journal shows only that lesson.
- Transcript and dashboard show a GPA trend by semester, calculated from final scores and, for the current semester, from the points so far.
- New navy day/night design with the KZ Unbounded font, the qoshqar muiz ornament, a 15-week semester strip, a time-of-day greeting, a neutral user icon, a tabbed profile, and a redesigned settings page for all three roles.
- A simpler welcome page: one hero with the current academic week.
