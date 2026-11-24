"""Access rules for class-scoped data (Section A and Section B).

HOD-ONLY POLICY (Department Management System, Module 3):

- Only an authenticated, active HOD may read or write Section A / Section B
  class data: dashboards, student lists, student profiles, attendance,
  attendance reports, timetables, class analytics and every other
  section-level record.
- Faculty, class coordinators and every other designation are DENIED by
  default. A ``ClassCoordinator`` designation never grants class access, and
  neither does a ``ClassFacultyAccess`` grant: those rows remain as
  administrative history but confer no read/write rights on class data.
- Every check happens in the backend on every request. Nothing is cached and
  nothing supplied by the frontend (role, class id, permissions) is trusted.
- Non-class, personal data (a faculty member's own assigned lectures, own
  tasks, own notifications, own profile) is scoped separately by the owning
  app and is not governed by this module.
"""

from accounts.permissions import IsHOD as IsHOD  # noqa: F401  (re-exported)


def holds_all_permissions(holder_permissions, required):
    if not required:
        return True
    held = set(holder_permissions or [])
    return set(required).issubset(held)


def accessible_class_ids(user, permissions=None):
    """Return IDs of the classes *user* may access.

    HOD-only: every active class for a HOD, nothing for anybody else.

    permissions: accepted for backwards compatibility. Because only the HOD
    can ever reach this list, the requirement is moot.
    """
    if user is None or not getattr(user, "is_authenticated", False):
        return []
    if not getattr(user, "is_hod", False):
        return []
    from classes.models import AcademicClass

    return list(AcademicClass.objects.filter(is_active=True).values_list("id", flat=True))


def user_can_access_class(user, department_class, permissions=None):
    """Boolean check: may *user* touch *department_class*? (HOD only.)"""
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    return bool(getattr(user, "is_hod", False))


def class_permissions_for(user, department_class):
    """Return the permission list *user* holds on *department_class*."""
    from classes.models import ClassFacultyAccess

    if user is not None and getattr(user, "is_hod", False):
        return list(ClassFacultyAccess.Permission.values)
    return []


def assert_class_access(user, department_class, permissions=None):
    """Raise an HTTP-appropriate DRF exception unless access requirements hold."""
    if user is None or not getattr(user, "is_authenticated", False):
        from rest_framework.exceptions import NotAuthenticated

        raise NotAuthenticated("Authentication required.")
    if not user_can_access_class(user, department_class, permissions):
        from rest_framework.exceptions import PermissionDenied

        raise PermissionDenied(
            "Only the HOD can access Section A and Section B class data."
        )
