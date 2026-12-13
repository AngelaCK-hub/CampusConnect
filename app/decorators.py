"""Role-based access control decorators."""

from functools import wraps

from flask import abort
from flask_login import current_user, login_required


def admin_required(view_func):
    """Restrict access to authenticated administrators only."""

    @wraps(view_func)
    @login_required
    def wrapped(*args, **kwargs):
        if not current_user.is_admin:
            abort(403)
        return view_func(*args, **kwargs)

    return wrapped


def student_required(view_func):
    """Restrict access to authenticated students only."""

    @wraps(view_func)
    @login_required
    def wrapped(*args, **kwargs):
        if not current_user.is_student:
            abort(403)
        return view_func(*args, **kwargs)

    return wrapped
