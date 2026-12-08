from django.conf import settings
from rest_framework.permissions import BasePermission


def _role(request) -> str:
    user = getattr(request, "user", None)
    if not user or not getattr(user, "is_authenticated", False):
        return ""
    return str(getattr(user, "role", "") or "").upper()


def require_roles(*allowed_roles):
    normalized = {r.upper() for r in allowed_roles}

    class RolePermission(BasePermission):
        message = "Forbidden: insufficient role permissions."

        def has_permission(self, request, view):
            if not request.user or not request.user.is_authenticated:
                return False
            return _role(request) in normalized

    return RolePermission


IsAdmin = require_roles("ADMIN")
IsAdminOrHR = require_roles("ADMIN", "HR")
IsAdminOrManager = require_roles("ADMIN", "MANAGER")
IsAdminHROrManager = require_roles("ADMIN", "HR", "MANAGER")


def is_super_admin_email(email: str) -> bool:
    if not email:
        return False
    protected = [e.lower() for e in getattr(settings, "SUPER_ADMIN_EMAILS", [])]
    return email.strip().lower() in protected
