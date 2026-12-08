import datetime
import bcrypt
import jwt
from django.conf import settings
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed


def hash_password(raw_password: str) -> str:
    salt = bcrypt.gensalt(rounds=10)
    return bcrypt.hashpw(raw_password.encode("utf-8"), salt).decode("utf-8")


def verify_password(raw_password: str, stored_hash: str) -> bool:
    if not raw_password or not stored_hash:
        return False
    try:
        return bcrypt.checkpw(raw_password.encode("utf-8"), stored_hash.encode("utf-8"))
    except Exception:
        return raw_password == stored_hash


def create_access_token(emp) -> str:
    role_name = (emp.role.name if emp.role else "EMPLOYEE").upper()
    dept_name = emp.department.name if emp.department else None
    now = datetime.datetime.now(datetime.timezone.utc)
    payload = {
        "id": str(emp.employee_id),
        "employeeCode": emp.employee_code,
        "email": emp.email,
        "role": role_name,
        "roleId": emp.role_id,
        "department": dept_name,
        "departmentId": emp.department_id,
        "iat": now,
        "exp": now + datetime.timedelta(hours=settings.JWT_ACCESS_HOURS),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm="HS256")


def create_refresh_token(emp) -> str:
    now = datetime.datetime.now(datetime.timezone.utc)
    payload = {
        "id": str(emp.employee_id),
        "email": emp.email,
        "type": "refresh",
        "iat": now,
        "exp": now + datetime.timedelta(days=settings.JWT_REFRESH_DAYS),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm="HS256")


class AuthenticatedEmployee:
    """Proxy user object mirroring Express req.user properties while holding the Employee ORM instance."""

    is_authenticated = True
    is_anonymous = False

    def __init__(self, employee, token_payload=None):
        self.employee = employee
        self.pk = employee.employee_id
        self.id = str(employee.employee_id)
        self.employee_id = str(employee.employee_id)
        self.employeeId = str(employee.employee_id)
        self.employeeCode = employee.employee_code
        self.email = employee.email
        self.first_name = employee.first_name
        self.last_name = employee.last_name
        self.name = f"{employee.first_name} {employee.last_name}".strip()
        self.role = (employee.role.name if employee.role else "EMPLOYEE").upper()
        self.roleId = employee.role_id
        self.department = employee.department.name if employee.department else None
        self.departmentId = employee.department_id
        self.designation = employee.designation
        self.token_payload = token_payload or {}

    def __getattr__(self, item):
        return getattr(self.employee, item)

    def __str__(self):
        return f"{self.email} ({self.role})"


class PatilOneJWTAuthentication(BaseAuthentication):
    def authenticate_header(self, request):
        return 'Bearer realm="api"'

    def authenticate(self, request):
        auth_header = request.headers.get("Authorization") or request.META.get("HTTP_AUTHORIZATION")
        if not auth_header:
            return None

        parts = auth_header.split()
        if len(parts) != 2 or parts[0].lower() != "bearer":
            return None

        token = parts[1].strip()
        if not token:
            return None

        try:
            payload = jwt.decode(token, settings.JWT_SECRET, algorithms=["HS256"])
        except jwt.ExpiredSignatureError:
            raise AuthenticationFailed({"error": "Token expired", "code": "TOKEN_EXPIRED"})
        except jwt.InvalidTokenError:
            raise AuthenticationFailed({"error": "Invalid token", "code": "INVALID_TOKEN"})

        user_id = payload.get("id")
        if not user_id:
            raise AuthenticationFailed({"error": "Invalid token payload"})

        from accounts.models import Employee

        emp = (
            Employee.objects.select_related("role", "department")
            .filter(employee_id=user_id, is_active=True)
            .first()
        )
        if not emp:
            raise AuthenticationFailed(
                {"error": "Account deactivated or deleted. Please contact HR.", "code": "ACCOUNT_INACTIVE"}
            )

        return (AuthenticatedEmployee(emp, payload), token)


try:
    from drf_spectacular.extensions import OpenApiAuthenticationExtension

    class PatilOneJWTAuthScheme(OpenApiAuthenticationExtension):
        target_class = "config.authentication.PatilOneJWTAuthentication"
        name = "bearerAuth"

        def get_security_definition(self, auto_schema):
            return {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}
except ImportError:
    pass
