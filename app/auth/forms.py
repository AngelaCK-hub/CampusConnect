"""WTForms definitions for authentication, profile, and password management."""

from flask_wtf import FlaskForm
from wtforms import BooleanField, PasswordField, StringField, SubmitField
from wtforms.validators import DataRequired, Email, EqualTo, Length, Regexp, ValidationError

from app.extensions import db
from app.models import User


class RegistrationForm(FlaskForm):
    """Public student registration form."""

    full_name = StringField(
        "Full Name",
        validators=[
            DataRequired(message="Full name is required."),
            Length(min=2, max=120, message="Full name must be 2 to 120 characters."),
        ],
    )
    email = StringField(
        "University Email",
        validators=[
            DataRequired(message="Email address is required."),
            Email(message="Enter a valid email address."),
            Length(max=180),
        ],
    )
    password = PasswordField(
        "Password",
        validators=[
            DataRequired(message="Password is required."),
            Length(min=8, max=128, message="Password must be at least 8 characters."),
            Regexp(
                r"^(?=.*[A-Za-z])(?=.*\d).+$",
                message="Password must include at least one letter and one number.",
            ),
        ],
    )
    confirm_password = PasswordField(
        "Confirm Password",
        validators=[
            DataRequired(message="Please confirm your password."),
            EqualTo("password", message="Passwords must match."),
        ],
    )
    submit = SubmitField("Create Student Account")

    def validate_email(self, field):
        normalized = (field.data or "").strip().lower()
        existing = db.session.scalar(
            db.select(User).where(User.email == normalized)
        )
        if existing is not None:
            raise ValidationError("An account with this email address already exists.")


class LoginForm(FlaskForm):
    """User sign-in form."""

    email = StringField(
        "Email Address",
        validators=[
            DataRequired(message="Email address is required."),
            Email(message="Enter a valid email address."),
        ],
    )
    password = PasswordField(
        "Password",
        validators=[DataRequired(message="Password is required.")],
    )
    remember_me = BooleanField("Keep me signed in")
    submit = SubmitField("Sign In")


class ProfileForm(FlaskForm):
    """Update authenticated user's display name."""

    full_name = StringField(
        "Full Name",
        validators=[
            DataRequired(message="Full name is required."),
            Length(min=2, max=120, message="Full name must be 2 to 120 characters."),
        ],
    )
    submit_profile = SubmitField("Save Profile")


class ChangePasswordForm(FlaskForm):
    """Change authenticated user's password after verifying current password."""

    current_password = PasswordField(
        "Current Password",
        validators=[DataRequired(message="Current password is required.")],
    )
    new_password = PasswordField(
        "New Password",
        validators=[
            DataRequired(message="New password is required."),
            Length(min=8, max=128, message="Password must be at least 8 characters."),
            Regexp(
                r"^(?=.*[A-Za-z])(?=.*\d).+$",
                message="Password must include at least one letter and one number.",
            ),
        ],
    )
    confirm_password = PasswordField(
        "Confirm New Password",
        validators=[
            DataRequired(message="Please confirm your new password."),
            EqualTo("new_password", message="New passwords must match."),
        ],
    )
    submit_password = SubmitField("Update Password")
