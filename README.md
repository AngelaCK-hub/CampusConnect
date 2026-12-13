# CampusConnect

CampusConnect is a full-stack university event discovery, registration, and management platform built with Python, Flask, SQLite/PostgreSQL, Flask-SQLAlchemy, Flask-Login, Flask-WTF, Bootstrap 5, and Chart.js.

## Features

### Authentication, Profiles & Role-Based Access Control
- Secure student registration and login with password hashing (`werkzeug.security`) and CSRF protection (`Flask-WTF`).
- Role-based access control separating **Students** and **Administrators** (`@student_required`, `@admin_required`).
- Public registration strictly assigns the `student` role and cannot be escalated via form tampering.
- Initial administrator accounts are provisioned securely via the `flask create-admin` CLI command.
- Self-service **Profile & Password Management** (`/account/profile`) for updating display names and changing passwords.

### Student Experience
- **Personalised Student Dashboard**: Live summary of upcoming registrations, waitlisted events, attended events, saved bookmarks, and recommended upcoming events.
- **Event Discovery**: Search across title/description and filter by category, department/audience, date window (`Today`, `Next 7 Days`, `Upcoming`, `Past`), and availability status (`Upcoming`, `Ongoing`, `Fully Booked`, `Completed`, `Cancelled`), with sorting (`Soonest`, `Popular`, `Newest`) and pagination.
- **Registration, Waitlist & Calendar Export**: Atomic capacity-enforced registration, automatic waitlist enrollment and promotion when seats open, eligible cancellation, one-click `.ics` calendar export, and event bookmarking.
- **QR Check-In Pass & Post-Event Feedback**: Printable SVG QR pass per confirmed registration, event announcements feed, in-app notification inbox (with optional SMTP email delivery), and verified-attendee star ratings/reviews.

### Administrator Experience
- **Administrator Dashboard**: Platform KPIs, average feedback rating, recent registration activity feed, and Chart.js visualisations (registrations by category, attendance breakdown, and event capacity utilisation).
- **Event Lifecycle & Announcements**: Create, edit, publish, unpublish (when no active/waitlisted registrations exist), cancel (auto-notifying participants), delete unused events, and publish event announcements.
- **Attendee Management, CSV Export & QR Check-In Desk**: Searchable paginated attendee roster, bulk attendance actions, CSV export (with UTF-8 BOM and formula-injection protection), waitlist queue view, and live QR/token check-in desk (`/admin/events/<id>/checkin`).
- **Audit Log**: Immutable administrative audit trail (`/admin/audit-logs`) tracking event, announcement, and attendance changes.

---

## Project Structure

```text
CampusConnect-main/
├── app/
│   ├── __init__.py              # Application factory, error handlers, security headers, CLI commands
│   ├── extensions.py            # SQLAlchemy, Migrate, LoginManager, CSRFProtect instances
│   ├── models.py                # Relational models (User, Event, Registration, Bookmark, Announcement, Feedback, Notification, AuditLog)
│   ├── decorators.py            # Role-based access decorators
│   ├── pagination.py            # Shared pagination helper
│   ├── services/                # Business logic and transaction-safe domain services
│   │   ├── audit_service.py
│   │   ├── event_service.py
│   │   ├── notification_service.py
│   │   ├── registration_service.py
│   │   └── stats_service.py
│   ├── auth/                    # Authentication, profile, password & notifications blueprint
│   ├── main/                    # Public landing page blueprint
│   ├── events/                  # Student event discovery, registration, waitlist, QR pass & dashboard blueprint
│   ├── admin/                   # Admin dashboard, event CRUD, CSV export, QR check-in & audit log blueprint
│   ├── static/                  # Custom CSS & JavaScript (Chart.js, bulk select, QR scanner)
│   └── templates/               # Modular Jinja2 templates, partials & error pages
├── migrations/                  # Alembic / Flask-Migrate schema migrations
├── tests/                       # Automated pytest suite
├── config.py                    # Development, Testing, and Production configurations
├── Dockerfile                   # Container image for production deployment
├── Procfile                     # Gunicorn + release migration process file
├── pytest.ini                   # Pytest configuration
├── requirements.txt             # Pinned Python dependencies
├── requirements-prod.txt        # Production server & PostgreSQL dependencies
├── .env.example                 # Environment variable template
└── run.py                       # Application entry point
```

---

## Database Design

The relational database uses eight tables enforced with SQLite `PRAGMA foreign_keys=ON`, check constraints, indexes, and uniqueness constraints:

1. **`users`**: `id`, `full_name`, `email` (unique), `password_hash`, `role` (`student` | `admin`), `created_at`
2. **`events`**: `id`, `title`, `description`, `category`, `department`, `venue`, `start_datetime`, `end_datetime`, `capacity` (`> 0`), `status` (`draft` | `published` | `cancelled`), `created_by` (FK -> `users.id`), `created_at`
3. **`registrations`**: `id`, `user_id` (FK), `event_id` (FK), `registration_date`, `status` (`registered` | `waitlisted` | `cancelled`), `attendance_status` (`pending` | `present` | `absent`), `checkin_token` (unique) — `uq_registration_user_event (user_id, event_id)`
4. **`bookmarks`**: `id`, `user_id` (FK), `event_id` (FK), `created_at` — `uq_bookmark_user_event (user_id, event_id)`
5. **`event_announcements`**: `id`, `event_id` (FK), `author_id` (FK), `title`, `message`, `created_at`
6. **`event_feedback`**: `id`, `event_id` (FK), `user_id` (FK), `rating` (`1..5`), `comment`, `created_at` — `uq_feedback_user_event (user_id, event_id)`
7. **`notifications`**: `id`, `user_id` (FK), `title`, `message`, `category`, `link_url`, `is_read`, `emailed`, `created_at`
8. **`audit_logs`**: `id`, `actor_id` (FK), `action`, `target_type`, `target_id`, `details`, `created_at`

---

## Installation & Local Setup

### 1. Create and Activate Virtual Environment

Windows (PowerShell):
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

macOS / Linux:
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Install Dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure Environment Variables

Copy `.env.example` to `.env` and set your `SECRET_KEY` (and optional `MAIL_*` settings if enabling SMTP email delivery):

```powershell
Copy-Item .env.example .env
```

### 4. Apply Database Migrations

```powershell
$env:FLASK_APP = "run.py"
flask db upgrade
```

### 5. Create an Initial Administrator Account

Interactive prompt (recommended):
```powershell
flask create-admin
```

Or using environment variables (`ADMIN_NAME`, `ADMIN_EMAIL`, `ADMIN_PASSWORD`):
```powershell
flask create-admin --from-env
```

### 6. Run the Application

```powershell
python run.py
```

Open `http://127.0.0.1:5000` in your browser.

---

## Production Deployment

For containerised or Linux PaaS deployments (with PostgreSQL via `DATABASE_URL` and `SECRET_KEY` set):

```bash
docker build -t campusconnect .
docker run -p 8000:8000 -e SECRET_KEY=... -e DATABASE_URL=postgresql://... campusconnect
```

---

## Running Automated Tests

The test suite uses `pytest` with an isolated configuration (`TestingConfig`), CSRF verification enabled, and concurrent registration testing:

```bash
pytest -v
```
