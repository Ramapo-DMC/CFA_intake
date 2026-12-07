"""
Who can do what.

There are two kinds of account that admins manage:

  Staff  – log in and record donations at any site.
  Admin  – everything staff can do, plus Manage Sites and Manage Staff.

Admin is a Django group named ADMIN_GROUP. Superusers can do everything too,
but they are invisible to admins: they never appear in Manage Staff and can't
be edited or deleted from there.
"""

from functools import wraps

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied

ADMIN_GROUP = "Admin"

ROLE_STAFF = "staff"
ROLE_ADMIN = "admin"
ROLE_CHOICES = [
    (ROLE_STAFF, "Staff: records donations at any site"),
    (ROLE_ADMIN, "Admin: also manages sites and staff"),
]


def is_admin(user) -> bool:
    if not (user.is_authenticated and user.is_active):
        return False
    return user.is_superuser or user.groups.filter(name=ADMIN_GROUP).exists()


def role_of(user) -> str:
    return ROLE_ADMIN if user.groups.filter(name=ADMIN_GROUP).exists() else ROLE_STAFF


def set_role(user, role: str) -> None:
    group, _ = Group.objects.get_or_create(name=ADMIN_GROUP)
    if role == ROLE_ADMIN:
        user.groups.add(group)
    else:
        user.groups.remove(group)


def managed_users():
    """Every account an admin may see and change: everyone but superusers."""
    return get_user_model().objects.filter(is_superuser=False)


def admin_required(view):
    @login_required
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not is_admin(request.user):
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return wrapper
