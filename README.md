# MiniLMS

**BIS** · Thursday, 16:00–19:00 · **Team 8**

| Student ID | GitHub username | My contribution |
| --- | --- | --- |
| 24B070520 | `salyamq` | Attendance, check-in, journals, semester progress, and end-term integration. |
| 24B031764 | `Zhabykbay-Batyrkhan` | Django and Chrome tests and the testing report. |
| 24B032026 | `Serikova-Shugyla` | Student and manager fluorography pages. |
| 24B032163 | `kulmuratovva` | News, campus forms, and protected file handling. |
| 24B031757 | `Rauan-07` | Campus data models, the migration, and the manager role and demo setup. |

A local learning management app built with Django and PostgreSQL, with video lessons, quizzes, assignments, course materials, and academic records. Teachers record attendance manually or open a timed check-in window. Students can check themselves in during that window and see only their own attendance history.

The interface supports English, Kazakh, and Russian, with light and dark themes. After signing in from the welcome page, students and teachers land in their own workspace. The main navigation links to the schedule, attendance, check-in, journal, and profile, plus role-specific grade or transcript pages. Course and lesson selectors preserve context when switching between teacher tools. Layouts support desktop and mobile.

## Quick start

Requires Python 3.10+ and PostgreSQL 14+.

```sh
git clone https://github.com/salyamq/bis-minilms.git
cd bis-minilms
./start.sh
```

Open **http://127.0.0.1:8000**. The first launch installs dependencies, creates a local `.env` with generated values, creates an isolated PostgreSQL cluster, applies migrations, and seeds the demo. Later launches preserve existing records and login passwords.

| Role | Username |
| --- | --- |
| Teacher | `teacher` |
| Student | `student` |
| Manager | `manager` |

New demo accounts use the `MINILMS_DEMO_PASSWORD` value in your locally generated `.env`. Additional student profiles are `student2`, `student3`, and `student4`.

## End-term demo

| Component | Status | What to show |
| --- | --- | --- |
| Functions | Works | Weekly timetable and free rooms, teacher attendance, timed student check-in, grade journal and semester progress, video quizzes, assignment submission, and fluorography upload. |
| Multi-language | Works | Switch between English, Russian, and Kazakh in the header. |
| Search | Works | Open **Search** and search `Databases` or `SQL`. Results include accessible video lessons, assignments, course materials, and news. |
| Admin panel | Works | Sign in as `manager`, open **Admin panel**, review a pending certificate, and use **Publish news**. |

See the [project analysis and diagrams](docs/ENDTERM.md), [demo walkthrough](docs/DEMO.md), and [AI usage](AI_USAGE.md).

Stop the website with `Ctrl+C`. PostgreSQL keeps running. To stop the database:

```sh
pg_ctl -D "$PWD/.postgres/data" stop
```

`start.sh` uses a private PostgreSQL cluster in `.postgres/` on port **55432**, bound to localhost with trust authentication. This configuration is intended for a local classroom demo. It does not change other PostgreSQL databases. Keep `.postgres/` to preserve your data.

## News and fluorography

- Under **News**, teachers can post to active students in a course they teach. Managers can publish university-wide announcements or announcements for teachers. The feed displays the announcements each signed-in role can read.
- In **Profile → Fluorography**, students upload a PDF, JPEG, or PNG certificate up to 10 MB with the examination date. Managers use the **Admin panel** to open the review queue, accept certificates, or return them with a note. Students can see their submission history and download their own files.
- For an existing local setup, apply the schema with `POSTGRES_PORT=55432 .venv/bin/python manage.py migrate`. The optional demo manager is provisioned by `seed_demo --with-demo-manager`. For other installations, link a `Manager` profile to a dedicated Django user.

## Automated checks

Run the Django suite against PostgreSQL with `POSTGRES_PORT=55432 .venv/bin/python manage.py test --noinput`. Django creates a separate test database. To run the browser suite, install Playwright with `.venv/bin/python -m pip install playwright`, then run `POSTGRES_PORT=55432 .venv/bin/python manage.py test attendance.browser_tests --noinput`. The browser suite uses installed Google Chrome by default. Set `MINILMS_BROWSER_CHANNEL=chromium` to use Playwright's Chromium after installing it with `.venv/bin/python -m playwright install chromium`.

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

Under **Grades → Final course grades**, the course teacher sets fixed limits totaling 100 for two midterms, assignments, the final exam, and video lessons if the course has them. The suggested allocation is 15 points for each midterm, 40 for the exam, and 30 for assignments. For courses with videos, the suggestion assigns 20 points to assignments and 10 to videos. The teacher enters the midterm and exam grades on this page and reviews homework under **Assignments**.

The assignment budget is divided equally across the course assignments and each review contributes its percentage of that share. Each video test contributes an equal share of the video budget on the first pass. The dashboard shows earned points, component limits, and which points are automatic or teacher-graded. The transcript uses calculated totals once the manual grades and outstanding assignment assessments are ready. Previously recorded final scores are preserved and displayed until a calculated total is available. The GPA uses the 4.00 scale and weights each finalized course by its credits.

The dashboard, video tests, journal, and transcript show an attendance warning at **30% or more** of marked lessons missed. The existing transcript rule assigns an F when absences exceed 30%. Late marks count as marked lessons and unmarked lessons are excluded.

Run `./start.sh` or `POSTGRES_PORT=55432 .venv/bin/python manage.py migrate` on an existing installation. The demo courses come with grading plans. For other courses, the assigned teacher sets up the plan on their final grades page.

## Manual attendance

Open **Attendance** and choose a course. The date defaults to today in Almaty. Use the calendar to open another date and the lesson selector when that date has several lessons. If the course has no lesson today, enter its topic and room to create one. Select **Present**, **Late**, **Absent**, or **Unmarked** for each student and click **Save attendance**. **Unmarked** clears the attendance record.

The demo includes two courses and four students. Information Systems meets on Tuesdays and Thursdays at 10:00–10:50 in room 302; Databases meets on Mondays, Wednesdays, and Fridays at 11:00–11:50 in room 204. Each demo week has the same five classes, starting October 19, 2026 and extending at least 31 days ahead. The last week is filled through Sunday so it has the complete weekly pattern. Startup extends this period while preserving existing lessons, marks, and passwords. New lessons start unmarked and ungraded. The seed no longer creates the old one-off demo workshops and seminars.

The schedule displays the signed-in user's courses in a weekly grid, with weekdays across the top and local times down the side. It opens on the current Almaty week. Use the arrows, **This week**, or the date picker to change weeks. Cards show the course, teacher, room, and time; teachers can open attendance from a card. The attendance lesson selector includes all dates for the selected course. Accounts are provided in advance.

Open **Schedule → Room availability**, select a date and time, and check which classrooms are free or occupied according to the schedules loaded in MiniLMS. A class occupies its room from its start time up to its end time. Local startup loads schedules for five demo teachers, including the teacher from `seed_demo`. Select a weekday of the current Almaty week at 10:30 to see both free and occupied rooms. The demo uses synthetic bookings.

## REST API

The API uses the same sign-in session as the website. Send the session cookie with requests and send the site's CSRF token in `X-CSRFToken` for updates.

| Method | Endpoint | Result |
| --- | --- | --- |
| GET | `/api/schedule/` | Schedule entries and their time zone |
| GET | `/api/rooms/?date=2026-11-24&time=10:30` | Room names and occupancy at the requested Almaty time |
| GET | `/api/grades/` | Lesson grades visible to the signed-in user |
| GET | `/api/attendance/` | Attendance records visible to the signed-in user |
| PATCH | `/api/lessons/<lesson_id>/enrollments/<enrollment_id>/grade/` | Set a lesson grade with `{"score": 85}` |
| PATCH | `/api/lessons/<lesson_id>/enrollments/<enrollment_id>/attendance/` | Set attendance with `{"status": "Present"}` |

Only the teacher assigned to the course can update records for its active enrollments. PATCH requests use `Content-Type: application/json` and require exactly one field. Grades must be whole numbers from 0 to 100. Attendance accepts `Present`, `Late`, or `Absent`. A `null` value clears the record. Invalid input returns HTTP 400 without changing the record.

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

The academic records store teachers, students, courses, grading plans, enrollments, lessons, attendance, lesson grades, and schedules. Teacher and student profiles link to Django users, which store usernames and password hashes. Lesson grades are unique per enrollment and lesson. Midterm and exam scores are stored on enrollments. The database requires the course grade limits to sum to 100 and schedule end times to be after their start times.

Lessons store optional check-in opening and closing timestamps. A database constraint requires both timestamps to be present or both absent, and the closing time must be later than the opening time. Student/course and enrollment/lesson pairs are unique. Enrollment and attendance statuses are constrained in PostgreSQL.

Manual saves, check-ins, window changes, and API updates lock the lesson row within a transaction. Teacher routes check course ownership. Student check-ins check active enrollment, window times, and existing attendance on the server. Incomplete rosters, unexpected enrollments, and invalid statuses are rejected without partial writes. Mutations require CSRF protection.

The application validates that an attendance record or grade's enrollment and lesson belong to the same course. Direct SQL and `bulk_create` bypass this application validation; use the website or model save methods to create records.

Migrations translate only known demo text to English while preserving customized content, marks, and passwords. Seeding is repeatable and preserves existing records.

Main files:

- `src/attendance/` contains Django models, views, migrations, tests, and seed commands.
- `src/templates/`, `src/static/`, and `src/locale/` contain views, styles, client scripts, and translations.
- `seed/` contains demo setup and the lecture catalog and clips.
- `docs/` contains the project analysis, diagrams, and demo evidence.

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

## Learning workspace (0.2.0)

The **Video lessons**, **Assignments**, **Course materials**, and **Settings** sections share the existing course permissions and navigation. The new interface is translated into English, Russian, and Kazakh.

Video lessons are provided by the system, not uploaded by teachers. Students watch at least 90% of a video, then answer questions with four options and one correct answer. A score of **50% or higher** unlocks the next video in that course. The server checks access on lesson pages, test submissions, playback updates, and video file requests. Retakes preserve all attempts and never erase an earlier pass. Teachers can open a video to see each student's viewing status, latest test score, and whether any attempt passed. Video playback is separate from attendance and final grades. The player supports resuming and playback up to 2x. Playback events estimate viewing; they do not prove attention.

Teachers create and edit assignments with instructions, attachments, and a deadline in Almaty time. Students submit text and/or files and may update their answer until it is reviewed. Existing attachments are kept, with a maximum of ten per answer. Late submissions are accepted and labelled. Teachers give a score from 0 to 100 and feedback. Assignment scores are separate from lesson and final course grades. Stale review forms are rejected to preserve a more recent submission or review.

Course materials provide a shared library for syllabi, presentations, and other resources. Teachers upload multiple files, rename their display titles, and delete resources; students open or download them. Assignment attachments and private student submissions use the same storage but retain their own permissions. Maximum upload: **10 files per request, 25 MB each**. Allowed types: PDF, Office documents, TXT, CSV, ZIP, PNG, JPEG, and WebP. Only verified PDF/image signatures permit inline preview; other files download as attachments. Files live in ignored `media/` and are served through authenticated views, including HTTP byte ranges for videos. Do not expose this directory as a public static/media URL.

Profiles support name, email, group (students), bio, and a photo (PNG/JPEG/WebP, up to 5 MB). Settings include password changes, in-app assignment/grade notifications, deadline reminders, and the app version. Language and theme remain in the top bar. Notifications and assignments due within seven days appear on the dashboard. Completed enrollments can read learning content; withdrawn enrollments cannot access it, and neither can submit new work.

`seed_demo` installs four short, silent English demo videos, their quizzes, introductory assignments, and course syllabi. Bundled MP4s require no network, FFmpeg, or Swift at startup. Repeat seeding preserves existing videos, questions, assignments, results, and passwords. The catalog and original slide text live in `seed/lectures/`. The optional `scripts/render_lecture_slides.swift` helper renders lecture slides on macOS.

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

Use existing lesson IDs and the actual MP4 durations. The command validates the catalog before inserting anything and skips lessons that already have a video, preserving their questions and results. Lessons are ordered by scheduled date and lesson ID within their course.

The release adds `AccountSettings`, `VideoLecture`, `QuizQuestion`, `VideoProgress`, `QuizAttempt`, `Assignment`, `Submission`, `LearningFile`, and `Notification` models in migration 0006. The video material table is `VideoLecture`; the teaching/resource file table is `LearningFile`, with optional assignment or submission ownership. Application model validation rejects course mismatches; direct SQL and bulk operations bypass that validation.

The [test report](docs/TEST_REPORT.md) documents **20 new acceptance tests** and the full regression run. Run the new checks with `POSTGRES_PORT=55432 .venv/bin/python manage.py test attendance.test_learning`.
