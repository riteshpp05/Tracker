import jwt
from django.conf import settings
from django.db.models import Q
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from config.authentication import (
    hash_password,
    verify_password,
    create_access_token,
    create_refresh_token,
)
from config.permissions import IsAdmin, IsAdminOrHR, IsAdminHROrManager, _role, is_super_admin_email
from config.utils import iso_date, iso_dt, is_valid_uuid
from accounts.models import Employee, UserRole, Department, Designation
from core.views import record_audit


def _serialize_user_auth(emp: Employee):
    role_name = (emp.role.name if emp.role else "EMPLOYEE").upper()
    dept_name = emp.department.name if emp.department else None
    return {
        "id": str(emp.employee_id),
        "employeeCode": emp.employee_code,
        "employee_code": emp.employee_code,
        "name": emp.full_name,
        "first_name": emp.first_name,
        "last_name": emp.last_name,
        "email": emp.email,
        "role": role_name,
        "roleId": emp.role_id,
        "department": dept_name,
        "departmentId": emp.department_id,
        "designation": emp.designation,
    }


def serialize_employee(emp: Employee):
    role_name = (emp.role.name if emp.role else "EMPLOYEE").upper()
    dept_name = emp.department.name if emp.department else None
    mgr = emp.module_manager
    rep_mgr = emp.reporting_manager
    return {
        "employee_id": str(emp.employee_id),
        "id": str(emp.employee_id),
        "employee_code": emp.employee_code,
        "first_name": emp.first_name,
        "last_name": emp.last_name,
        "full_name": emp.full_name,
        "name": emp.full_name,
        "email": emp.email,
        "role": role_name,
        "role_name": role_name,
        "role_id": emp.role_id,
        "department": dept_name,
        "department_id": emp.department_id,
        "department_name": dept_name,
        "designation": emp.designation,
        "module_manager_id": str(mgr.employee_id) if mgr else None,
        "module_manager_name": mgr.full_name if mgr else None,
        "reporting_manager_id": str(rep_mgr.employee_id) if rep_mgr else (str(mgr.employee_id) if mgr else None),
        "phone": emp.phone,
        "gender": emp.gender,
        "date_of_birth": iso_date(emp.date_of_birth),
        "joining_date": iso_date(emp.joining_date),
        "is_active": emp.is_active,
        "uan_number": emp.uan_number,
        "pf_number": emp.pf_number,
        "esic_number": emp.esic_number,
        "pan_number": emp.pan_number,
        "bank_account_number": emp.bank_account_number,
        "bank_name": emp.bank_name,
        "ifsc_code": emp.ifsc_code,
        "bank_branch": emp.bank_branch,
        "work_location": emp.work_location,
        "work_state": emp.work_state,
        "location_policy_id": str(emp.location_policy_id) if emp.location_policy_id else None,
        "calculation_mode": emp.calculation_mode,
        "net_take_home_monthly": float(emp.net_take_home_monthly or 0),
        "pf_ceiling_mode": emp.pf_ceiling_mode,
        "pf_capped_at_15k": emp.pf_capped_at_15k,
        "pf_applicable": emp.pf_applicable,
        "esic_applicable": emp.esic_applicable,
        "pt_applicable": emp.pt_applicable,
        "lwf_applicable": emp.lwf_applicable,
        "pt_state": emp.pt_state,
        "tax_regime": emp.tax_regime,
        "vpf_monthly_amount": float(emp.vpf_monthly_amount or 0),
        "is_post_2014_epf_joiner": emp.is_post_2014_epf_joiner,
        "employment_status": emp.employment_status,
        "avatar_url": emp.avatar_url,
        "created_at": iso_dt(emp.created_at),
        "updated_at": iso_dt(emp.updated_at),
    }


@api_view(["POST"])
@permission_classes([AllowAny])
def auth_login(request):
    email = (request.data.get("email") or "").strip().lower()
    password = request.data.get("password") or ""
    if not email or not password:
        return Response({"error": "Email and password are required"}, status=400)

    emp = Employee.objects.select_related("role", "department").filter(email__iexact=email).first()
    if not emp:
        return Response({"error": "Invalid email or password"}, status=401)
    if not emp.is_active:
        return Response({"error": "Your account has been deactivated. Please contact HR."}, status=401)

    if not verify_password(password, emp.password):
        return Response({"error": "Invalid email or password"}, status=401)

    access_token = create_access_token(emp)
    refresh_token = create_refresh_token(emp)
    record_audit(request, "LOGIN", "Employee", entity_id=emp.employee_id, actor=emp)
    return Response(
        {
            "accessToken": access_token,
            "refreshToken": refresh_token,
            "user": _serialize_user_auth(emp),
        }
    )


@api_view(["POST"])
@permission_classes([AllowAny])
def auth_refresh(request):
    token = request.data.get("refreshToken")
    if not token:
        return Response({"error": "Refresh token is required"}, status=400)
    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=["HS256"])
    except jwt.ExpiredSignatureError:
        return Response({"error": "Refresh token expired"}, status=401)
    except jwt.InvalidTokenError:
        return Response({"error": "Invalid refresh token"}, status=401)

    emp = (
        Employee.objects.select_related("role", "department")
        .filter(employee_id=payload.get("id"), is_active=True)
        .first()
    )
    if not emp:
        return Response({"error": "User not found or inactive"}, status=401)

    return Response(
        {
            "accessToken": create_access_token(emp),
            "refreshToken": create_refresh_token(emp),
            "user": _serialize_user_auth(emp),
        }
    )


@api_view(["POST"])
@permission_classes([AllowAny])
def auth_logout(request):
    return Response({"message": "Logged out successfully"})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def auth_change_password(request):
    current_password = request.data.get("currentPassword") or ""
    new_password = request.data.get("newPassword") or ""
    if not current_password or not new_password:
        return Response({"error": "Current and new password are required"}, status=400)
    if len(new_password) < 6:
        return Response({"error": "New password must be at least 6 characters"}, status=400)

    emp = request.user.employee
    if not verify_password(current_password, emp.password):
        return Response({"error": "Current password is incorrect"}, status=401)

    emp.password = hash_password(new_password)
    emp.save(update_fields=["password", "updated_at"])
    record_audit(request, "CHANGE_PASSWORD", "Employee", entity_id=emp.employee_id)
    return Response({"message": "Password changed successfully"})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def employee_departments(request):
    depts = [{"id": d.id, "name": d.name, "description": d.description} for d in Department.objects.all().order_by("id")]
    return Response({"departments": depts, "data": depts, "count": len(depts)})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def employee_managers(request):
    qs = Employee.objects.select_related("role", "department").filter(
        role__name__in=["MANAGER", "ADMIN", "HR"],
        is_active=True,
    ).order_by("first_name", "last_name")
    managers = [serialize_employee(m) for m in qs]
    return Response({"managers": managers, "count": len(managers)})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def employees_by_manager(request, manager_id):
    qs = Employee.objects.select_related("role", "department", "module_manager").filter(
        Q(module_manager__employee_id=manager_id) | Q(reporting_manager__employee_id=manager_id),
        is_active=True,
    ).order_by("first_name", "last_name")
    rows = [serialize_employee(e) for e in qs]
    return Response({"employees": rows, "team": rows, "count": len(rows)})


def _resolve_role(val):
    if val is None or val == "":
        return UserRole.objects.filter(name__iexact="EMPLOYEE").first()
    if str(val).isdigit():
        return UserRole.objects.filter(id=int(val)).first()
    return UserRole.objects.filter(name__iexact=str(val).strip()).first()


def _resolve_department(val):
    if val is None or val == "":
        return None
    if str(val).isdigit():
        return Department.objects.filter(id=int(val)).first()
    return Department.objects.filter(name__iexact=str(val).strip()).first()


def _generate_employee_code():
    existing = Employee.objects.values_list("employee_code", flat=True)
    max_num = 0
    for code in existing:
        if code and "-" in code:
            part = code.split("-")[-1]
            if part.isdigit():
                max_num = max(max_num, int(part))
    return f"SH-{max_num + 1:03d}"


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def employees_list_create(request):
    if request.method == "GET":
        qs = Employee.objects.select_related("role", "department", "module_manager", "reporting_manager").all()
        role_f = request.GET.get("role")
        dept_f = request.GET.get("department") or request.GET.get("departmentId")
        active_f = request.GET.get("isActive")
        search_f = request.GET.get("search")

        if role_f and role_f != "All":
            qs = qs.filter(role__name__iexact=role_f)
        if dept_f and dept_f != "All":
            if str(dept_f).isdigit():
                qs = qs.filter(department_id=int(dept_f))
            else:
                qs = qs.filter(department__name__iexact=dept_f)
        if active_f is not None and active_f != "":
            qs = qs.filter(is_active=(str(active_f).lower() == "true"))
        if search_f:
            qs = qs.filter(
                Q(first_name__icontains=search_f)
                | Q(last_name__icontains=search_f)
                | Q(email__icontains=search_f)
                | Q(employee_code__icontains=search_f)
            )
        rows = [serialize_employee(e) for e in qs.order_by("employee_code")]
        return Response({"employees": rows, "count": len(rows)})

    # Create employee (ADMIN or HR)
    if _role(request) not in ("ADMIN", "HR"):
        return Response({"error": "Only Admin or HR can create employees"}, status=403)

    d = request.data
    email = (d.get("email") or "").strip().lower()
    first_name = (d.get("first_name") or d.get("firstName") or "").strip()
    last_name = (d.get("last_name") or d.get("lastName") or "").strip()
    if not email or not first_name:
        return Response({"error": "email and first_name are required"}, status=400)
    if Employee.objects.filter(email__iexact=email).exists():
        return Response({"error": "Email already exists"}, status=409)

    emp_code = (d.get("employee_code") or d.get("employeeCode") or "").strip() or _generate_employee_code()
    if Employee.objects.filter(employee_code__iexact=emp_code).exists():
        return Response({"error": "Employee code already exists"}, status=409)

    role_obj = _resolve_role(d.get("role") or d.get("roleId"))
    if not role_obj:
        return Response({"error": "Invalid role"}, status=400)
    dept_obj = _resolve_department(d.get("department") or d.get("departmentId"))
    mgr_id = d.get("module_manager_id") or d.get("moduleManagerId") or d.get("reporting_manager_id")
    mgr_obj = Employee.objects.filter(employee_id=mgr_id).first() if is_valid_uuid(mgr_id) else None
    raw_pw = d.get("password") or "password123"

    emp = Employee.objects.create(
        employee_code=emp_code,
        first_name=first_name,
        last_name=last_name,
        email=email,
        password=hash_password(raw_pw),
        role=role_obj,
        department=dept_obj,
        designation=d.get("designation") or "Software Engineer",
        module_manager=mgr_obj,
        reporting_manager=mgr_obj,
        phone=d.get("phone"),
        gender=d.get("gender") or "Male",
        joining_date=d.get("joining_date") or d.get("joiningDate") or None,
        pan_number=d.get("pan_number") or d.get("panNumber"),
        uan_number=d.get("uan_number") or d.get("uanNumber"),
        work_location=d.get("work_location") or "Pune Baner HQ",
        work_state=d.get("work_state") or "Maharashtra",
        pt_state=d.get("pt_state") or "Maharashtra",
        is_active=True,
    )
    record_audit(request, "CREATE_EMPLOYEE", "Employee", entity_id=emp.employee_id, new_values={"employee_code": emp.employee_code})
    return Response({"message": "Employee created successfully", "employee": serialize_employee(emp)}, status=201)


def _find_employee(identifier):
    qs = Employee.objects.select_related("role", "department", "module_manager", "reporting_manager")
    if is_valid_uuid(identifier):
        return qs.filter(employee_id=identifier).first()
    return qs.filter(Q(employee_code__iexact=identifier) | Q(email__iexact=identifier)).first()


@api_view(["GET", "PUT", "PATCH", "DELETE"])
@permission_classes([IsAuthenticated])
def employee_detail(request, pk):
    emp = _find_employee(pk)
    if not emp:
        return Response({"error": "Employee not found"}, status=404)

    if request.method == "GET":
        return Response({"employee": serialize_employee(emp)})

    if request.method in ("PUT", "PATCH"):
        if _role(request) not in ("ADMIN", "HR") and str(emp.employee_id) != request.user.id:
            return Response({"error": "Forbidden"}, status=403)
        d = request.data
        new_email = d.get("email")
        if new_email and new_email.strip().lower() != emp.email.lower():
            if Employee.objects.filter(email__iexact=new_email.strip()).exclude(employee_id=emp.employee_id).exists():
                return Response({"error": "Email already in use"}, status=409)
            emp.email = new_email.strip().lower()

        if "first_name" in d or "firstName" in d:
            emp.first_name = (d.get("first_name") or d.get("firstName") or emp.first_name).strip()
        if "last_name" in d or "lastName" in d:
            emp.last_name = (d.get("last_name") or d.get("lastName") or emp.last_name).strip()
        if "designation" in d:
            emp.designation = d["designation"]
        if "phone" in d:
            emp.phone = d["phone"]
        if "gender" in d:
            emp.gender = d["gender"]
        if "role" in d or "roleId" in d:
            new_role = _resolve_role(d.get("role") if "role" in d else d.get("roleId"))
            if new_role:
                if is_super_admin_email(emp.email) and new_role.name.upper() != "ADMIN":
                    return Response({"error": "Protected super admin role cannot be changed"}, status=403)
                emp.role = new_role
        if "department" in d or "departmentId" in d:
            emp.department = _resolve_department(d.get("department") if "department" in d else d.get("departmentId"))
        if "module_manager_id" in d or "moduleManagerId" in d:
            mgr_id = d.get("module_manager_id") or d.get("moduleManagerId")
            emp.module_manager = Employee.objects.filter(employee_id=mgr_id).first() if is_valid_uuid(mgr_id) else None
        if "password" in d and d["password"]:
            emp.password = hash_password(d["password"])
        if "is_active" in d or "isActive" in d:
            active_val = d.get("is_active") if "is_active" in d else d.get("isActive")
            if is_super_admin_email(emp.email) and not active_val:
                return Response({"error": "Protected super admin cannot be deactivated"}, status=403)
            emp.is_active = bool(active_val)
        emp.save()
        record_audit(request, "UPDATE_EMPLOYEE", "Employee", entity_id=emp.employee_id)
        return Response({"message": "Employee updated successfully", "employee": serialize_employee(emp)})

    # DELETE -> soft deactivate
    if _role(request) not in ("ADMIN", "HR"):
        return Response({"error": "Only Admin or HR can deactivate employees"}, status=403)
    if is_super_admin_email(emp.email):
        return Response({"error": "Protected super admin account cannot be deactivated"}, status=403)
    emp.is_active = False
    emp.employment_status = "INACTIVE"
    emp.save(update_fields=["is_active", "employment_status", "updated_at"])
    record_audit(request, "DEACTIVATE_EMPLOYEE", "Employee", entity_id=emp.employee_id)
    return Response({"message": "Employee deactivated successfully", "employee": serialize_employee(emp)})


@api_view(["PATCH", "POST"])
@permission_classes([IsAdminOrHR])
def employee_reactivate(request, pk):
    emp = _find_employee(pk)
    if not emp:
        return Response({"error": "Employee not found"}, status=404)
    emp.is_active = True
    emp.employment_status = "ACTIVE"
    emp.save(update_fields=["is_active", "employment_status", "updated_at"])
    return Response({"message": "Employee reactivated successfully", "employee": serialize_employee(emp)})


@api_view(["PATCH", "POST"])
@permission_classes([IsAdminOrHR])
def employee_deactivate(request, pk):
    emp = _find_employee(pk)
    if not emp:
        return Response({"error": "Employee not found"}, status=404)
    if is_super_admin_email(emp.email):
        return Response({"error": "Protected super admin account cannot be deactivated"}, status=403)
    emp.is_active = False
    emp.employment_status = "INACTIVE"
    emp.save(update_fields=["is_active", "employment_status", "updated_at"])
    return Response({"message": "Employee deactivated successfully", "employee": serialize_employee(emp)})
