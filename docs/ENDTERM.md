# MiniLMS project analysis

## Problem and users

Students need one place to check their schedule, submit course work, and track which semester points come from automatic activities and which require a teacher's assessment. Teachers need to record attendance and review course work. Campus managers need to publish announcements and process submitted certificates with access restricted by role.

## Aim

Build a small learning management system that students, teachers, and campus managers can use to complete their daily academic and administrative tasks.

## Objectives

1. Let an enrolled student find a scheduled lesson, complete a timed check-in, and see the resulting attendance status.
2. Let a teacher publish an assignment, review a submission, and record a score that appears in the student's progress breakdown.
3. Provide an English, Russian, and Kazakh interface and search results scoped to the current user's access.
4. Let a student upload a certificate and a manager accept or return it through a dedicated review queue.
5. Start a clean clone with generated local configuration, synthetic demo data, and repeatable tests.

## Competitor analysis

| System | What it does well | Trade-off for this project | MiniLMS design choice |
| --- | --- | --- | --- |
| Moodle LMS | Configurable courses, calendars, gradebook, activity tracking, and plug-ins. | A broader setup requires more course and site configuration for a small team. | Preconfigured seed courses and a compact separation of student, teacher, and manager tasks. |
| Canvas LMS | Assignments, quizzes, gradebook, and an administrator-enabled attendance tool. | Attendance depends on the course configuration and an enabled tool. | A built-in temporary student check-in window and teacher roster feed the same journal. |
| Google Classroom | Straightforward class setup, assignments, and announcements. | Class participation uses Google accounts and school account configuration. | A self-hosted demo with local roles, classroom availability, semester points, and certificate review. |

Vendor documentation: [Moodle features](https://docs.moodle.org/503/en/Features), [Canvas assignments](https://community.instructure.com/en/en/kb/articles/662741-what-are-assignments), [Canvas attendance](https://community.instructure.com/en/instructure/kb/articles/660704-unknown), [Google Classroom class creation](https://support.google.com/edu/classroom/answer/6020273). The trade-offs are our assessment for the project scope.

## SWOT

| Strengths | Weaknesses |
| --- | --- |
| Integrated attendance, check-in, progress, search, and review workflows. Seed data and documented tests support repeatable demos. | PostgreSQL is required. Search uses case-insensitive substring matching, and demo media uses local storage. |
| **Opportunities** | **Threats** |
| Add per-course analytics, better search ranking, and an institutional identity provider after the demo. | Incorrect deployment settings or permissions could expose uploaded documents. Concurrent changes require careful testing. |

## Use cases

![Use-case diagram for students, teachers, and managers](diagrams/use-cases.svg)

Students use check-in, learning content, assignments, and certificates. Teachers open check-in windows, grade work, and find free rooms. Managers publish announcements and review certificates. Search follows the same course access and news audience rules.

## Entity relationships

![Core academic ER diagram with primary and foreign keys](diagrams/er.svg)

The diagram shows the six central academic entities. The `Enrollment` table links a student with a course. An `AttendanceRecord` refers to one enrollment and one lesson. Teacher, student, and manager profiles link to Django users. `FluorographyCertificate` references the student and the reviewing manager. `NewsPost` references its author and optionally a course.

## Architecture

![MiniLMS frontend, Django backend, PostgreSQL and protected file storage](diagrams/architecture.svg)

| Technology | Purpose |
| --- | --- |
| Django 5.2 and Python 3 | Authenticated views, forms, templates, permissions, ORM, and migrations. |
| PostgreSQL | Academic records, enrollments, sessions, announcements, and review statuses. |
| HTML, CSS, and JavaScript | Responsive screens, theme and language controls, and check-in timing. |
| Django TestCase and Playwright | Automated application and Chrome browser checks. |
