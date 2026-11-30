# End-term demo and verification

## Run the demo

From a fresh checkout, run `./start.sh` and open `http://127.0.0.1:8000`. Log in as `student`, `teacher`, or `manager`. The password for newly seeded accounts is the generated `MINILMS_DEMO_PASSWORD` value in your local `.env`.

| Component | Steps in the demo | Evidence |
| --- | --- | --- |
| Five or more functions | View semester progress, open the timetable and room availability, mark a student present as a teacher, open a seeded assignment, and upload a synthetic certificate from a student profile. | [Student dashboard](screenshots/student-progress.png), [academic views](../src/attendance/views.py), [learning views](../src/attendance/learning.py) |
| Multi-language | On Search, switch from English to Russian and Kazakh in the header. The page and navigation labels change while the query remains visible. | [Kazakh search](screenshots/kazakh-search.png), [Russian catalog](../src/locale/ru/LC_MESSAGES/django.po), [Kazakh catalog](../src/locale/kk/LC_MESSAGES/django.po) |
| Search | Search `SQL` and open the matching video. Publish an announcement as a manager and search for it as a student. | [Search results](screenshots/search.png), [search view](../src/attendance/search.py) |
| Admin panel | Sign in as `manager`, open the pending queue, review a synthetic certificate, and accept it. The student can see the decision in Profile. | [Admin panel](screenshots/admin-panel.png), [panel and review views](../src/attendance/campus.py) |

## Verification

- Clean clone of the end-term candidate. The native starter created `.env`, set up an isolated PostgreSQL cluster on a separate local port, applied migrations, seeded all three roles, and hosted the app.
- Automated Django and Chrome run. All 105 tests passed against a temporary PostgreSQL database, including course-scoped search and the manager-only review queue.
- Clean-clone Chrome walkthrough. Checked dashboard, timetable, room availability, attendance save, assignment detail, search, EN/RU/KK, certificate upload and approval, a student's denied access to the admin panel, and news publishing.
- Git history scan. Checked tracked snapshots for common provider-token and private-key signatures. No alerts matched. Older commits retain the project's sample local defaults. The current setup generates secrets locally, and the repository tracks only the empty configuration fields in `.env.example`.

Browser screenshots use synthetic demo records and a synthetic certificate. The generated `.env`, database, and uploaded media stay outside the repository.
