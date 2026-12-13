"""Database models for CampusConnect."""

from datetime import datetime

from flask_login import UserMixin
from sqlalchemy import CheckConstraint, Index, UniqueConstraint
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db, login_manager


def current_time() -> datetime:
    """Return consistent naive local timestamp without microseconds."""
    return datetime.now().replace(microsecond=0)


class User(UserMixin, db.Model):
    """Registered student or administrator account."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('student', 'admin')", name="ck_user_role"),
    )

    ROLE_STUDENT = "student"
    ROLE_ADMIN = "admin"

    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(180), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(20), nullable=False, default=ROLE_STUDENT, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=current_time)

    created_events = db.relationship(
        "Event",
        back_populates="creator",
        lazy="dynamic",
        foreign_keys="Event.created_by",
    )
    registrations = db.relationship(
        "Registration",
        back_populates="user",
        lazy="dynamic",
        cascade="all, delete-orphan",
    )

    def set_password(self, password: str) -> None:
        """Hash and store the user's password securely."""
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        """Verify a plaintext password against the stored hash."""
        return check_password_hash(self.password_hash, password)

    @property
    def is_admin(self) -> bool:
        """Return True when the user has administrator privileges."""
        return self.role == self.ROLE_ADMIN

    @property
    def is_student(self) -> bool:
        """Return True when the user has student privileges."""
        return self.role == self.ROLE_STUDENT

    def __repr__(self) -> str:
        return f"<User {self.id} {self.email} ({self.role})>"


@login_manager.user_loader
def load_user(user_id: str):
    """Load user for Flask-Login session management."""
    if not user_id or not user_id.isdigit():
        return None
    return db.session.get(User, int(user_id))


class Event(db.Model):
    """University event created and managed by administrators."""

    __tablename__ = "events"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'published', 'cancelled')",
            name="ck_event_status",
        ),
        CheckConstraint("capacity > 0", name="ck_event_capacity_positive"),
        CheckConstraint(
            "end_datetime > start_datetime",
            name="ck_event_end_after_start",
        ),
        Index("ix_events_status_start", "status", "start_datetime"),
    )

    STATUS_DRAFT = "draft"
    STATUS_PUBLISHED = "published"
    STATUS_CANCELLED = "cancelled"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(160), nullable=False)
    description = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(60), nullable=False, index=True)
    venue = db.Column(db.String(160), nullable=False)
    start_datetime = db.Column(db.DateTime, nullable=False, index=True)
    end_datetime = db.Column(db.DateTime, nullable=False)
    capacity = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(20), nullable=False, default=STATUS_DRAFT, index=True)
    created_by = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    created_at = db.Column(db.DateTime, nullable=False, default=current_time)

    creator = db.relationship(
        "User",
        back_populates="created_events",
        foreign_keys=[created_by],
    )
    registrations = db.relationship(
        "Registration",
        back_populates="event",
        lazy="dynamic",
        cascade="all, delete-orphan",
    )

    @property
    def active_registrations_count(self) -> int:
        """Count currently active ('registered') attendees."""
        return self.registrations.filter_by(status=Registration.STATUS_REGISTERED).count()

    @property
    def available_spaces(self) -> int:
        """Remaining spots for active registrations."""
        return max(0, self.capacity - self.active_registrations_count)

    @property
    def is_full(self) -> bool:
        """Return True when active registrations have reached capacity."""
        return self.available_spaces <= 0

    @property
    def time_phase(self) -> str:
        """Temporal state relative to current time: upcoming, ongoing, or completed."""
        now = current_time()
        if now > self.end_datetime:
            return "completed"
        if self.start_datetime <= now <= self.end_datetime:
            return "ongoing"
        return "upcoming"

    @property
    def display_status(self) -> str:
        """Unified display state for UI badges and filtering."""
        if self.status == self.STATUS_DRAFT:
            return "draft"
        if self.status == self.STATUS_CANCELLED:
            return "cancelled"
        phase = self.time_phase
        if phase == "completed":
            return "completed"
        if phase == "ongoing":
            return "ongoing"
        if self.is_full:
            return "full"
        return "upcoming"

    @property
    def display_status_label(self) -> str:
        """Human-readable label for display_status."""
        labels = {
            "draft": "Draft",
            "cancelled": "Cancelled",
            "completed": "Completed",
            "ongoing": "Ongoing",
            "full": "Fully Booked",
            "upcoming": "Upcoming",
        }
        return labels.get(self.display_status, "Upcoming")

    @property
    def is_registration_open(self) -> bool:
        """Return True when students can currently register for this event."""
        return (
            self.status == self.STATUS_PUBLISHED
            and self.time_phase == "upcoming"
            and not self.is_full
        )

    def __repr__(self) -> str:
        return f"<Event {self.id} {self.title!r} ({self.status})>"


class Registration(db.Model):
    """Student registration and attendance record for an event."""

    __tablename__ = "registrations"
    __table_args__ = (
        UniqueConstraint("user_id", "event_id", name="uq_registration_user_event"),
        CheckConstraint(
            "status IN ('registered', 'cancelled')",
            name="ck_registration_status",
        ),
        CheckConstraint(
            "attendance_status IN ('pending', 'present', 'absent')",
            name="ck_registration_attendance_status",
        ),
        Index("ix_registrations_event_status", "event_id", "status"),
    )

    STATUS_REGISTERED = "registered"
    STATUS_CANCELLED = "cancelled"

    ATTENDANCE_PENDING = "pending"
    ATTENDANCE_PRESENT = "present"
    ATTENDANCE_ABSENT = "absent"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    event_id = db.Column(
        db.Integer,
        db.ForeignKey("events.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    registration_date = db.Column(db.DateTime, nullable=False, default=current_time)
    status = db.Column(
        db.String(20), nullable=False, default=STATUS_REGISTERED, index=True
    )
    attendance_status = db.Column(
        db.String(20), nullable=False, default=ATTENDANCE_PENDING
    )

    user = db.relationship("User", back_populates="registrations")
    event = db.relationship("Event", back_populates="registrations")

    @property
    def can_cancel(self) -> bool:
        """Return True if registration is eligible for student cancellation."""
        if self.status != self.STATUS_REGISTERED:
            return False
        if self.event.status == Event.STATUS_CANCELLED:
            return False
        if self.attendance_status == self.ATTENDANCE_PRESENT:
            return False
        return current_time() < self.event.start_datetime

    def __repr__(self) -> str:
        return (
            f"<Registration {self.id} user={self.user_id} "
            f"event={self.event_id} status={self.status}>"
        )
