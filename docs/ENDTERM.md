# MiniLMS project analysis

## Problem and users

Students need one place to check their schedule, submit course work, and track which semester points come from automatic activities and which require a teacher's assessment. Teachers need to record attendance and review course work. Campus managers need to publish announcements and process submitted certificates with access restricted by role.

## Aim

Build, by the end of week 15 of the Fall 2026 semester, a trilingual (EN/KK/RU) learning management system in which students, teachers, and campus managers complete 10 core academic and administrative tasks — from weekly attendance to a GPA trend — in one role-protected web app.

## Objectives

1. Let an enrolled student find a scheduled lesson, complete a timed check-in, and see the resulting attendance status.
2. Give every course 15 weekly lessons (week 8 midterm, week 15 endterm) and let a teacher grade each week so the points appear in the student's journal, transcript, and GPA trend.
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

**Decision:** build MiniLMS as a self-hosted Django app focused on the KBTU-style weekly cycle (15 weeks, attendance, points, GPA trend) instead of extending Moodle or Classroom. Strengths cover our users' daily tasks; we accept PostgreSQL as a dependency and reduce the document-exposure threat with role checks and authenticated downloads.

## Use cases

![Use-case diagram for students, teachers, and managers](diagrams/use-cases.svg)

Four actors: **User** (common parent) signs in, switches language and theme, searches from the Dashboard, and edits the profile. **Student** checks in, views the journal by week and the transcript with the GPA trend, watches videos, submits assignments, and uploads a fluorography certificate. **Teacher** takes attendance for a chosen week, opens check-in, grades weekly lessons, the midterm and the endterm, manages assignments, and publishes course news. **Manager** publishes news and reviews certificates in the admin panel. 15 use cases in total.

## Entity relationships

![Core academic ER diagram with primary and foreign keys](diagrams/er.svg)

The diagram shows eight central entities. `Enrollment` resolves the many-to-many relationship between `Student` and `Course`. `AttendanceRecord` and `Grade` each refer to one enrollment and one lesson (unique together). `Lesson.kind` marks the midterm (week 8) and endterm (week 15) lessons. `CourseGradingPlan` is one-to-one with `Course` and must total 100 points. Teacher, student, and manager profiles link to Django users. `FluorographyCertificate` references the student and the reviewing manager. `NewsPost` references its author and optionally a course.

## Architecture

![MiniLMS frontend, Django backend, PostgreSQL and protected file storage](diagrams/architecture.svg)

| Technology | Purpose |
| --- | --- |
| Django 5.2 and Python 3 | Authenticated views, forms, templates, permissions, ORM, and migrations. |
| PostgreSQL | Academic records, enrollments, sessions, announcements, and review statuses. |
| HTML, CSS, and JavaScript | Responsive screens, theme and language controls, and check-in timing. |
| Django TestCase and Playwright | Automated application and Chrome browser checks. |
