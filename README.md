# CampusConnect

CampusConnect is a full-stack university event discovery, registration, and management platform built with Python, Flask, SQLite, Flask-SQLAlchemy, Flask-Login, Flask-WTF, Bootstrap 5, and Chart.js.

## Features

### Authentication & Role-Based Access Control
- Secure student registration and login with password hashing (`werkzeug.security`) and CSRF protection (`Flask-WTF`).
- Role-based access control separating **Students** and **Administrators** (`@student_required`, `@admin_required`).
- Public registration strictly assigns the `student` role and cannot be escalated via form tampering.
- Initial administrator accounts are provisioned securely via the `flask create-admin` CLI command.

### Student Experience
- **Personalised Student Dashboard**: Live summary of upcoming registrations, total active registrations, attended events, cancelled registrations, and recommended upcoming events.
- **Event Discovery**: Browse published and cancelled events with search across title/description and filters for category, date window (`Today`, `Next 7 Days`, `Upcoming`, `Past`), and availability status (`Upcoming`, `Ongoing`, `Fully Booked`, `Completed`, `Cancelled`).
- **Event Details & Registration**: Real-time seat availability, atomic capacity-enforced registration, duplicate registration prevention, and eligible cancellation before an event begins.
- **Registration History**: Complete log of past events, attendance status (`Present`, `Absent`, `Pending`), and cancelled registrations.

### Administrator Experience
- **Administrator Dashboard**: Platform KPIs, recent registration activity feed, and Chart.js visualisations (registrations by category, attendance breakdown, and event capacity utilisation).
- **Event Lifecycle Management**: Create, edit, publish, unpublish (when no active registrations exist), cancel, and delete unused events with server-side validation.
- **Attendee & Attendance Management**: Inspect active and cancelled attendee rosters per event and mark attendance (`Present`, `Absent`, `Pending`).

---

## Project Structure

```text
CampusConnect-main/
├── app/
│   ├── __init__.py              # Application factory, error handlers, security headers, CLI commands
│   ├── extensions.py            # SQLAlchemy, Migrate, LoginManager, CSRFProtect instances
│   ├── models.py                # User, Event, and Registration relational models
│   ├── decorators.py            # Role-based access decorators
│   ├── services/                # Business logic and transaction-safe domain services
│   │   ├── event_service.py
│   │   ├── registration_service.py
│   │   └── stats_service.py
│   ├── auth/                    # Authentication blueprint & forms
│   ├── main/                    # Public landing page blueprint
│   ├── events/                  # Student event discovery, registration & dashboard blueprint
│   ├── admin/                   # Admin dashboard, event CRUD & attendance blueprint
│   ├── static/                  # Custom CSS & JavaScript (Chart.js integration)
│   └── templates/               # Modular Jinja2 templates, partials & error pages
├── migrations/                  # Alembic / Flask-Migrate schema migrations
├── tests/                       # Automated pytest suite
├── config.py                    # Development, Testing, and Production configurations
├── pytest.ini                   # Pytest configuration
├── requirements.txt             # Pinned Python dependencies
├── .env.example                 # Environment variable template
└── run.py                       # Application entry point
```

---

## Database Design

The SQLite database uses three core relational tables enforced with foreign keys (`PRAGMA foreign_keys=ON`), check constraints, indexes, and a composite uniqueness constraint:

1. **`users`**
   - `id` (PK), `full_name`, `email` (unique, indexed), `password_hash`, `role` (`student` | `admin`, indexed), `created_at`
2. **`events`**
   - `id` (PK), `title`, `description`, `category` (indexed), `venue`, `start_datetime` (indexed), `end_datetime`, `capacity` (`> 0`), `status` (`draft` | `published` | `cancelled`, indexed), `created_by` (FK -> `users.id`), `created_at`
3. **`registrations`**
   - `id` (PK), `user_id` (FK -> `users.id`), `event_id` (FK -> `events.id`), `registration_date`, `status` (`registered` | `cancelled`), `attendance_status` (`pending` | `present` | `absent`)
   - Unique constraint: `uq_registration_user_event (user_id, event_id)`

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

Copy `.env.example` to `.env` and set your `SECRET_KEY`:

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

## Running Automated Tests

The test suite uses `pytest` with an isolated configuration (`TestingConfig`), CSRF verification enabled, and concurrent registration testing:

```bash
pytest -v
```
