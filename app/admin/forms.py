"""WTForms definitions for administrator event management and announcements."""

from flask_wtf import FlaskForm
from wtforms import (
    DateTimeLocalField,
    IntegerField,
    SelectField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.fields import SelectChoice
from wtforms.validators import DataRequired, Length, NumberRange, ValidationError


class EventForm(FlaskForm):
    """Create or edit a university event."""

    title = StringField(
        "Event Title",
        validators=[
            DataRequired(message="Event title is required."),
            Length(min=3, max=160, message="Title must be 3 to 160 characters."),
        ],
    )
    category = SelectField(
        "Category",
        validators=[DataRequired(message="Please choose a category.")],
        choices=[],
    )
    department = SelectField(
        "Department / Audience",
        validators=[DataRequired(message="Please choose an audience.")],
        choices=[],
    )
    venue = StringField(
        "Venue / Location",
        validators=[
            DataRequired(message="Venue is required."),
            Length(min=2, max=160, message="Venue must be 2 to 160 characters."),
        ],
    )
    start_datetime = DateTimeLocalField(
        "Start Date & Time",
        format="%Y-%m-%dT%H:%M",
        validators=[DataRequired(message="Start date and time is required.")],
    )
    end_datetime = DateTimeLocalField(
        "End Date & Time",
        format="%Y-%m-%dT%H:%M",
        validators=[DataRequired(message="End date and time is required.")],
    )
    capacity = IntegerField(
        "Capacity",
        validators=[
            DataRequired(message="Capacity is required."),
            NumberRange(min=1, max=100000, message="Capacity must be at least 1."),
        ],
    )
    description = TextAreaField(
        "Description",
        validators=[
            DataRequired(message="Description is required."),
            Length(min=10, message="Description must be at least 10 characters."),
        ],
    )
    status = SelectField(
        "Initial Publication Status",
        choices=[
            SelectChoice("draft", "Save as Draft"),
            SelectChoice("published", "Publish Immediately"),
        ],
        default="published",
    )
    submit = SubmitField("Save Event")

    def validate_end_datetime(self, field):
        if (
            self.start_datetime.data is not None
            and field.data is not None
            and field.data <= self.start_datetime.data
        ):
            raise ValidationError("End date and time must be after the start date and time.")


class AnnouncementForm(FlaskForm):
    """Publish an update or schedule change notice to event participants."""

    title = StringField(
        "Announcement Title",
        validators=[
            DataRequired(message="Announcement title is required."),
            Length(min=3, max=140, message="Title must be 3 to 140 characters."),
        ],
    )
    message = TextAreaField(
        "Message",
        validators=[
            DataRequired(message="Announcement message is required."),
            Length(min=5, message="Message must be at least 5 characters."),
        ],
    )
    submit = SubmitField("Post Announcement")
