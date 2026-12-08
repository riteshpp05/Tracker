import csv
import io
from django.db import transaction
from django.db.models import Sum, Q
from django.http import HttpResponse
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from config.permissions import IsAdmin, IsAdminOrHR, IsAdminOrManager, _role
from config.utils import (
    hhmm_to_minutes,
    parse_hours_or_minutes_input,
    minutes_to_hhmm,
    minutes_to_readable,
    iso_date,
    iso_dt,
    is_valid_uuid,
)
from accounts.models import Department, Employee
from core.views import record_audit
from projects.models import (
    ClientMaster,
    ProjectStatus,
    ProjectMaster,
    ProjectManagerAssignment,
    ProjectAssignment,
    TicketStatus,
    TicketMaster,
    TicketAssignment,
    TicketManagerScope,
    TicketHoursUpdateHistory,
    TaskMaster,
)
from projects.recalculation_helper import recalculate_ticket_entries


# ============================================================
# CLIENTS
# ============================================================
def serialize_client(c: ClientMaster):
    return {
        "client_id": str(c.client_id),
        "id": str(c.client_id),
        "client_code": c.client_code,
        "client_name": c.client_name,
        "contact_person": c.contact_person,
        "contact_email": c.contact_email,
        "contact_phone": c.contact_phone,
        "address": c.address,
        "is_active": c.is_active,
        "created_at": iso_dt(c.created_at),
        "updated_at": iso_dt(c.updated_at),
    }


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def clients_list_create(request):
    if request.method == "GET":
        qs = ClientMaster.objects.all().order_by("-is_active", "client_name")
        is_active = request.GET.get("isActive")
        search = request.GET.get("search")
        if is_active in ("true", "false"):
            qs = qs.filter(is_active=(is_active == "true"))
        if search:
            qs = qs.filter(Q(client_name__icontains=search) | Q(client_code__icontains=search))
        rows = [serialize_client(c) for c in qs]
        return Response({"clients": rows, "count": len(rows)})

    if _role(request) not in ("ADMIN", "MANAGER", "HR"):
        return Response({"error": "Forbidden"}, status=403)

    d = request.data
    name = (d.get("client_name") or d.get("clientName") or "").strip()
    code = (d.get("client_code") or d.get("clientCode") or "").strip()
    if not name:
        return Response({"error": "Client name is required"}, status=400)
    if not code:
        code = f"CL-{ClientMaster.objects.count() + 1:03d}"
    if ClientMaster.objects.filter(client_code__iexact=code).exists():
        return Response({"error": "Client code already exists"}, status=409)

    c = ClientMaster.objects.create(
        client_code=code,
        client_name=name,
        contact_person=d.get("contact_person") or d.get("contactPerson"),
        contact_email=d.get("contact_email") or d.get("contactEmail"),
        contact_phone=d.get("contact_phone") or d.get("contactPhone"),
        address=d.get("address"),
    )
    record_audit(request, "CREATE_CLIENT", "Client", entity_id=c.client_id)
    return Response({"message": "Client created successfully", "client": serialize_client(c)}, status=201)


@api_view(["GET", "PUT", "PATCH", "DELETE"])
@permission_classes([IsAuthenticated])
def client_detail(request, pk):
    c = ClientMaster.objects.filter(client_id=pk).first() if is_valid_uuid(pk) else ClientMaster.objects.filter(client_code__iexact=pk).first()
    if not c:
        return Response({"error": "Client not found"}, status=404)

    if request.method == "GET":
        return Response({"client": serialize_client(c)})

    if _role(request) not in ("ADMIN", "MANAGER", "HR"):
        return Response({"error": "Forbidden"}, status=403)

    if request.method in ("PUT", "PATCH"):
        d = request.data
        if "client_name" in d or "clientName" in d:
            c.client_name = (d.get("client_name") or d.get("clientName") or c.client_name).strip()
        if "client_code" in d or "clientCode" in d:
            new_code = (d.get("client_code") or d.get("clientCode") or "").strip()
            if new_code and ClientMaster.objects.filter(client_code__iexact=new_code).exclude(client_id=c.client_id).exists():
                return Response({"error": "Client code already exists"}, status=409)
            if new_code:
                c.client_code = new_code
        for k1, k2, attr in [
            ("contact_person", "contactPerson", "contact_person"),
            ("contact_email", "contactEmail", "contact_email"),
            ("contact_phone", "contactPhone", "contact_phone"),
        ]:
            if k1 in d or k2 in d:
                setattr(c, attr, d.get(k1) if k1 in d else d.get(k2))
        if "address" in d:
            c.address = d["address"]
        if "is_active" in d or "isActive" in d:
            c.is_active = bool(d.get("is_active") if "is_active" in d else d.get("isActive"))
        c.save()
        return Response({"message": "Client updated successfully", "client": serialize_client(c)})

    c.is_active = False
    c.save(update_fields=["is_active", "updated_at"])
    return Response({"message": "Client deactivated successfully", "client": serialize_client(c)})


@api_view(["PATCH", "POST"])
@permission_classes([IsAdminOrManager])
def client_reactivate(request, pk):
    c = ClientMaster.objects.filter(client_id=pk).first()
    if not c:
        return Response({"error": "Client not found"}, status=404)
    c.is_active = True
    c.save(update_fields=["is_active", "updated_at"])
    return Response({"message": "Client reactivated successfully", "client": serialize_client(c)})


# ============================================================
# PROJECTS
# ============================================================
def _resolve_project_status(val):
    if val is None or val == "":
        return ProjectStatus.objects.filter(name__iexact="In Progress").first() or ProjectStatus.objects.first()
    if str(val).isdigit():
        return ProjectStatus.objects.filter(id=int(val)).first()
    return ProjectStatus.objects.filter(name__iexact=str(val).strip()).first()


def serialize_project(p: ProjectMaster):
    mgrs = list(
        ProjectManagerAssignment.objects.select_related("manager")
        .filter(project=p, is_active=True)
    )
    return {
        "project_id": str(p.project_id),
        "id": str(p.project_id),
        "project_name": p.project_name,
        "zoho_crm_code": p.zoho_crm_code,
        "client_id": str(p.client_id) if p.client_id else None,
        "client_name": p.client.client_name if p.client else None,
        "client_code": p.client.client_code if p.client else None,
        "status": p.status.name if p.status else "In Progress",
        "status_id": p.status_id,
        "start_date": iso_date(p.start_date),
        "end_date": iso_date(p.end_date),
        "billable_hours": int(p.billable_hours or 0),
        "billable_hours_hhmm": minutes_to_hhmm(p.billable_hours or 0),
        "billable_hours_readable": minutes_to_readable(p.billable_hours or 0),
        "description": p.description,
        "is_active": p.is_active,
        "managers": [
            {
                "project_manager_assignment_id": str(m.id),
                "manager_id": str(m.manager_id),
                "manager_name": m.manager.full_name,
                "email": m.manager.email,
                "employee_code": m.manager.employee_code,
            }
            for m in mgrs
        ],
        "created_at": iso_dt(p.created_at),
        "updated_at": iso_dt(p.updated_at),
    }


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def projects_list_create(request):
    if request.method == "GET":
        qs = ProjectMaster.objects.select_related("client", "status").all()
        if _role(request) == "MANAGER":
            managed_ids = list(
                ProjectManagerAssignment.objects.filter(
                    manager__employee_id=request.user.id, is_active=True
                ).values_list("project_id", flat=True)
            )
            # Only restrict if query ?scoped=true or non-admin list? Express manager got all or scoped; keep scoped when query asks or all for dropdowns
            if request.GET.get("myProjects") == "true" and managed_ids:
                qs = qs.filter(project_id__in=managed_ids)

        is_active = request.GET.get("isActive")
        if is_active in ("true", "false"):
            qs = qs.filter(is_active=(is_active == "true"))
        client_id = request.GET.get("clientId")
        if client_id and is_valid_uuid(client_id):
            qs = qs.filter(client_id=client_id)
        status_f = request.GET.get("status")
        if status_f:
            qs = qs.filter(status__name__iexact=status_f)
        search = request.GET.get("search")
        if search:
            qs = qs.filter(Q(project_name__icontains=search) | Q(zoho_crm_code__icontains=search))

        rows = [serialize_project(p) for p in qs.order_by("-is_active", "project_name")]
        return Response({"projects": rows, "count": len(rows)})

    if _role(request) not in ("ADMIN", "MANAGER"):
        return Response({"error": "Only Admin or Manager can create projects"}, status=403)

    d = request.data
    name = (d.get("project_name") or d.get("projectName") or "").strip()
    if not name:
        return Response({"error": "Project name is required"}, status=400)
    zoho_code = (d.get("zoho_crm_code") or d.get("zohoCrmCode") or "").strip() or None
    if zoho_code and ProjectMaster.objects.filter(zoho_crm_code__iexact=zoho_code).exists():
        return Response({"error": "Zoho CRM code already exists"}, status=409)

    client_id = d.get("client_id") or d.get("clientId")
    client_obj = ClientMaster.objects.filter(client_id=client_id).first() if is_valid_uuid(client_id) else None
    status_obj = _resolve_project_status(d.get("status") or d.get("statusId"))
    bill_mins = parse_hours_or_minutes_input(d.get("billable_hours") if "billable_hours" in d else d.get("billableHours"))

    with transaction.atomic():
        p = ProjectMaster.objects.create(
            project_name=name,
            zoho_crm_code=zoho_code,
            client=client_obj,
            status=status_obj,
            start_date=d.get("start_date") or d.get("startDate") or None,
            end_date=d.get("end_date") or d.get("endDate") or None,
            billable_hours=bill_mins,
            description=d.get("description") or "",
        )
        manager_ids = d.get("managerIds") or d.get("manager_ids") or []
        for mid in manager_ids:
            if is_valid_uuid(mid):
                mgr = Employee.objects.filter(employee_id=mid).first()
                if mgr:
                    ProjectManagerAssignment.objects.get_or_create(
                        project=p, manager=mgr, defaults={"assigned_by": request.user.employee, "is_active": True}
                    )
    record_audit(request, "CREATE_PROJECT", "Project", entity_id=p.project_id)
    return Response({"message": "Project created successfully", "project": serialize_project(p)}, status=201)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def projects_by_client(request, client_id):
    qs = ProjectMaster.objects.select_related("client", "status").filter(client_id=client_id).order_by("project_name")
    rows = [serialize_project(p) for p in qs]
    return Response({"projects": rows, "count": len(rows)})


@api_view(["GET", "PUT", "PATCH", "DELETE"])
@permission_classes([IsAuthenticated])
def project_detail(request, pk):
    p = ProjectMaster.objects.select_related("client", "status").filter(project_id=pk).first()
    if not p:
        return Response({"error": "Project not found"}, status=404)

    if request.method == "GET":
        return Response({"project": serialize_project(p)})

    if _role(request) not in ("ADMIN", "MANAGER"):
        return Response({"error": "Forbidden"}, status=403)

    if request.method in ("PUT", "PATCH"):
        d = request.data
        if "project_name" in d or "projectName" in d:
            p.project_name = (d.get("project_name") or d.get("projectName") or p.project_name).strip()
        if "zoho_crm_code" in d or "zohoCrmCode" in d:
            zc = (d.get("zoho_crm_code") or d.get("zohoCrmCode") or "").strip() or None
            if zc and ProjectMaster.objects.filter(zoho_crm_code__iexact=zc).exclude(project_id=p.project_id).exists():
                return Response({"error": "Zoho CRM code already exists"}, status=409)
            p.zoho_crm_code = zc
        if "client_id" in d or "clientId" in d:
            cid = d.get("client_id") or d.get("clientId")
            p.client = ClientMaster.objects.filter(client_id=cid).first() if is_valid_uuid(cid) else None
        if "status" in d or "statusId" in d:
            st = _resolve_project_status(d.get("status") if "status" in d else d.get("statusId"))
            if st:
                p.status = st
        if "start_date" in d or "startDate" in d:
            p.start_date = d.get("start_date") or d.get("startDate") or None
        if "end_date" in d or "endDate" in d:
            p.end_date = d.get("end_date") or d.get("endDate") or None
        if "billable_hours" in d or "billableHours" in d:
            p.billable_hours = parse_hours_or_minutes_input(
                d.get("billable_hours") if "billable_hours" in d else d.get("billableHours")
            )
        if "description" in d:
            p.description = d["description"]
        if "is_active" in d or "isActive" in d:
            p.is_active = bool(d.get("is_active") if "is_active" in d else d.get("isActive"))
        p.save()
        return Response({"message": "Project updated successfully", "project": serialize_project(p)})

    p.is_active = False
    p.save(update_fields=["is_active", "updated_at"])
    return Response({"message": "Project deactivated successfully", "project": serialize_project(p)})


@api_view(["PATCH", "POST"])
@permission_classes([IsAdmin])
def project_reactivate(request, pk):
    p = ProjectMaster.objects.filter(project_id=pk).first()
    if not p:
        return Response({"error": "Project not found"}, status=404)
    p.is_active = True
    p.save(update_fields=["is_active", "updated_at"])
    return Response({"message": "Project reactivated successfully", "project": serialize_project(p)})


# ============================================================
# TASKS
# ============================================================
def serialize_task(t: TaskMaster):
    return {
        "task_id": str(t.task_id),
        "id": str(t.task_id),
        "task": t.task,
        "task_name": t.task,
        "department": t.department_id,
        "department_id": t.department_id,
        "department_name": t.department.name if t.department else None,
        "internal_project": t.internal_project,
        "description": t.description,
        "is_active": t.is_active,
        "created_at": iso_dt(t.created_at),
        "updated_at": iso_dt(t.updated_at),
    }


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def tasks_departments(request):
    depts = [{"id": d.id, "name": d.name, "description": d.description} for d in Department.objects.all().order_by("name")]
    return Response({"departments": depts, "count": len(depts)})


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def tasks_list_create(request):
    if request.method == "GET":
        qs = TaskMaster.objects.select_related("department").all()
        is_active = request.GET.get("isActive")
        if is_active in ("true", "false"):
            qs = qs.filter(is_active=(is_active == "true"))
        dept = request.GET.get("departmentId") or request.GET.get("department")
        if dept:
            if str(dept).isdigit():
                qs = qs.filter(department_id=int(dept))
            else:
                qs = qs.filter(department__name__iexact=dept)
        rows = [serialize_task(t) for t in qs.order_by("-is_active", "task")]
        return Response({"tasks": rows, "count": len(rows)})

    if _role(request) not in ("ADMIN", "MANAGER"):
        return Response({"error": "Only Admin or Manager can create tasks"}, status=403)
    d = request.data
    task_name = (d.get("task") or d.get("taskName") or "").strip()
    if not task_name:
        return Response({"error": "Task name is required"}, status=400)
    dept_val = d.get("department") or d.get("departmentId")
    dept_obj = (
        Department.objects.filter(id=int(dept_val)).first()
        if dept_val and str(dept_val).isdigit()
        else Department.objects.filter(name__iexact=str(dept_val or "")).first()
    )
    t = TaskMaster.objects.create(
        task=task_name,
        department=dept_obj,
        internal_project=bool(d.get("internal_project") or d.get("internalProject") or False),
        description=d.get("description") or "",
    )
    return Response({"message": "Task created successfully", "task": serialize_task(t)}, status=201)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def tasks_by_department(request):
    dept = request.GET.get("departmentId") or request.GET.get("department")
    internal = request.GET.get("internalProject") or request.GET.get("isInternal")
    qs = TaskMaster.objects.select_related("department").filter(is_active=True)
    if dept:
        if str(dept).isdigit():
            qs = qs.filter(Q(department_id=int(dept)) | Q(department__isnull=True))
        else:
            qs = qs.filter(Q(department__name__iexact=dept) | Q(department__isnull=True))
    if internal in ("true", "false"):
        qs = qs.filter(internal_project=(internal == "true"))
    rows = [serialize_task(t) for t in qs.order_by("task")]
    return Response({"tasks": rows, "count": len(rows)})


@api_view(["GET", "PUT", "PATCH", "DELETE"])
@permission_classes([IsAuthenticated])
def task_detail(request, pk):
    t = TaskMaster.objects.select_related("department").filter(task_id=pk).first()
    if not t:
        return Response({"error": "Task not found"}, status=404)
    if request.method == "GET":
        return Response({"task": serialize_task(t)})
    if _role(request) not in ("ADMIN", "MANAGER"):
        return Response({"error": "Forbidden"}, status=403)
    if request.method in ("PUT", "PATCH"):
        d = request.data
        if "task" in d or "taskName" in d:
            t.task = (d.get("task") or d.get("taskName") or t.task).strip()
        if "department" in d or "departmentId" in d:
            dv = d.get("department") if "department" in d else d.get("departmentId")
            t.department = (
                Department.objects.filter(id=int(dv)).first()
                if dv and str(dv).isdigit()
                else Department.objects.filter(name__iexact=str(dv or "")).first()
            )
        if "internal_project" in d or "internalProject" in d:
            t.internal_project = bool(d.get("internal_project") if "internal_project" in d else d.get("internalProject"))
        if "description" in d:
            t.description = d["description"]
        if "is_active" in d or "isActive" in d:
            t.is_active = bool(d.get("is_active") if "is_active" in d else d.get("isActive"))
        t.save()
        return Response({"message": "Task updated successfully", "task": serialize_task(t)})
    t.is_active = False
    t.save(update_fields=["is_active", "updated_at"])
    return Response({"message": "Task deactivated successfully", "task": serialize_task(t)})


@api_view(["PATCH", "POST"])
@permission_classes([IsAdminOrManager])
def task_reactivate(request, pk):
    t = TaskMaster.objects.filter(task_id=pk).first()
    if not t:
        return Response({"error": "Task not found"}, status=404)
    t.is_active = True
    t.save(update_fields=["is_active", "updated_at"])
    return Response({"message": "Task reactivated successfully", "task": serialize_task(t)})


# ============================================================
# TICKETS
# ============================================================
def _resolve_ticket_status(val):
    if val is None or val == "":
        return TicketStatus.objects.filter(name__iexact="Open").first() or TicketStatus.objects.first()
    if str(val).isdigit():
        return TicketStatus.objects.filter(id=int(val)).first()
    return TicketStatus.objects.filter(name__iexact=str(val).strip()).first()


def serialize_ticket(t: TicketMaster):
    return {
        "ticket_id": str(t.ticket_id),
        "id": str(t.ticket_id),
        "ticket_name": t.ticket_name,
        "zoho_crm_code": t.zoho_crm_code,
        "project_id": str(t.project_id),
        "project_name": t.project.project_name if t.project else None,
        "client_id": str(t.project.client_id) if (t.project and t.project.client_id) else None,
        "client_name": t.project.client.client_name if (t.project and t.project.client) else None,
        "status": t.status.name if t.status else "Open",
        "status_id": t.status_id,
        "estimated_hours": int(t.estimated_hours or 0),
        "approved_hours": int(t.approved_hours or 0),
        "billable_hours": int(t.billable_hours or 0),
        "estimated_hours_hhmm": minutes_to_hhmm(t.estimated_hours or 0),
        "approved_hours_hhmm": minutes_to_hhmm(t.approved_hours or 0),
        "billable_hours_hhmm": minutes_to_hhmm(t.billable_hours or 0),
        "start_date": iso_date(t.start_date),
        "end_date": iso_date(t.end_date),
        "description": t.description,
        "is_active": t.is_active,
        "created_at": iso_dt(t.created_at),
        "updated_at": iso_dt(t.updated_at),
    }


def _check_project_budget(project_id, requested_billable_mins, exclude_ticket_id=None):
    proj = ProjectMaster.objects.filter(project_id=project_id).first()
    if not proj:
        return {"budgetNotSet": True, "allowed": True, "remainingMinutes": 0, "projectBudget": 0}
    proj_budget = int(proj.billable_hours or 0)
    if proj_budget == 0:
        return {"budgetNotSet": True, "allowed": True, "remainingMinutes": 0, "projectBudget": 0}
    qs = TicketMaster.objects.filter(project_id=project_id, is_active=True)
    if exclude_ticket_id:
        qs = qs.exclude(ticket_id=exclude_ticket_id)
    used = int(qs.aggregate(total=Sum("billable_hours"))["total"] or 0)
    remaining = max(0, proj_budget - used)
    return {
        "budgetNotSet": False,
        "allowed": requested_billable_mins <= remaining,
        "remainingMinutes": remaining,
        "projectBudget": proj_budget,
        "usedMinutes": used,
    }


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def ticket_statuses(request):
    rows = [{"id": s.id, "name": s.name} for s in TicketStatus.objects.all().order_by("id")]
    return Response({"statuses": rows})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def manager_projects_tickets(request):
    uid = request.user.id
    role = _role(request)
    if role == "ADMIN":
        projs = ProjectMaster.objects.filter(is_active=True)
    else:
        proj_ids = list(
            ProjectManagerAssignment.objects.filter(manager__employee_id=uid, is_active=True).values_list(
                "project_id", flat=True
            )
        )
        projs = ProjectMaster.objects.filter(project_id__in=proj_ids, is_active=True)

    result = []
    for p in projs.select_related("client", "status"):
        p_dict = serialize_project(p)
        tks = TicketMaster.objects.select_related("status", "project__client").filter(project=p, is_active=True)
        p_dict["tickets"] = [serialize_ticket(t) for t in tks]
        result.append(p_dict)
    return Response({"projects": result, "data": result})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def manager_tickets_export(request):
    uid = request.user.id
    role = _role(request)
    if role == "ADMIN":
        qs = TicketMaster.objects.select_related("project__client", "status").filter(is_active=True)
    else:
        proj_ids = ProjectManagerAssignment.objects.filter(manager__employee_id=uid, is_active=True).values_list(
            "project_id", flat=True
        )
        qs = TicketMaster.objects.select_related("project__client", "status").filter(
            project_id__in=proj_ids, is_active=True
        )

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Ticket Name", "CRM Code", "Project", "Client", "Status", "Estimated", "Approved", "Billable"])
    for t in qs:
        writer.writerow([
            t.ticket_name,
            t.zoho_crm_code or "",
            t.project.project_name if t.project else "",
            t.project.client.client_name if (t.project and t.project.client) else "",
            t.status.name if t.status else "",
            minutes_to_hhmm(t.estimated_hours),
            minutes_to_hhmm(t.approved_hours),
            minutes_to_hhmm(t.billable_hours),
        ])
    resp = HttpResponse(buf.getvalue(), content_type="text/csv")
    resp["Content-Disposition"] = 'attachment; filename="manager_tickets.csv"'
    return resp


@api_view(["GET"])
@permission_classes([IsAdminOrManager])
def ticket_hours_requests(request):
    qs = TicketHoursUpdateHistory.objects.select_related("ticket__project", "requested_by", "reviewed_by").all()
    if _role(request) == "MANAGER":
        qs = qs.filter(requested_by__employee_id=request.user.id)
    status_f = request.GET.get("status")
    if status_f:
        qs = qs.filter(status__iexact=status_f)
    rows = [
        {
            "id": str(r.id),
            "ticket_id": str(r.ticket_id),
            "ticket_name": r.ticket.ticket_name,
            "project_name": r.ticket.project.project_name if r.ticket.project else None,
            "requested_by": str(r.requested_by_id),
            "requested_by_name": r.requested_by.full_name,
            "old_estimated_hours": r.old_estimated_hours,
            "new_estimated_hours": r.new_estimated_hours,
            "old_approved_hours": r.old_approved_hours,
            "new_approved_hours": r.new_approved_hours,
            "old_billable_hours": r.old_billable_hours,
            "new_billable_hours": r.new_billable_hours,
            "reason": r.reason,
            "status": r.status,
            "review_notes": r.review_notes,
            "created_at": iso_dt(r.created_at),
            "reviewed_at": iso_dt(r.reviewed_at),
        }
        for r in qs.order_by("-created_at")
    ]
    return Response({"requests": rows, "count": len(rows)})


@api_view(["PATCH", "POST"])
@permission_classes([IsAdmin])
def ticket_hours_request_approve(request, request_id):
    req_obj = TicketHoursUpdateHistory.objects.select_related("ticket").filter(id=request_id).first()
    if not req_obj:
        return Response({"error": "Hours request not found"}, status=404)
    if req_obj.status != "PENDING":
        return Response({"error": "Request has already been processed"}, status=400)

    t = req_obj.ticket
    budget = _check_project_budget(t.project_id, req_obj.new_billable_hours, exclude_ticket_id=t.ticket_id)
    if not budget["budgetNotSet"] and not budget["allowed"]:
        return Response({"error": "Approved billable hours exceed project budget", "remainingMinutes": budget["remainingMinutes"]}, status=400)

    with transaction.atomic():
        t.estimated_hours = req_obj.new_estimated_hours
        t.approved_hours = req_obj.new_approved_hours
        t.billable_hours = req_obj.new_billable_hours
        t.save(update_fields=["estimated_hours", "approved_hours", "billable_hours", "updated_at"])
        req_obj.status = "APPROVED"
        req_obj.reviewed_by = request.user.employee
        req_obj.reviewed_at = timezone.now()
        req_obj.review_notes = request.data.get("reviewNotes") or request.data.get("notes") or "Approved"
        req_obj.save()
        recalculate_ticket_entries(str(t.ticket_id))

    return Response({"message": "Ticket hours update request approved", "ticket": serialize_ticket(t)})


@api_view(["PATCH", "POST"])
@permission_classes([IsAdmin])
def ticket_hours_request_reject(request, request_id):
    req_obj = TicketHoursUpdateHistory.objects.filter(id=request_id).first()
    if not req_obj:
        return Response({"error": "Hours request not found"}, status=404)
    if req_obj.status != "PENDING":
        return Response({"error": "Request has already been processed"}, status=400)
    req_obj.status = "REJECTED"
    req_obj.reviewed_by = request.user.employee
    req_obj.reviewed_at = timezone.now()
    req_obj.review_notes = request.data.get("reason") or request.data.get("reviewNotes") or "Rejected"
    req_obj.save()
    return Response({"message": "Ticket hours update request rejected"})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def ticket_budget_info(request, pk):
    t_or_p_type = request.GET.get("type")
    if t_or_p_type == "project":
        project_id = pk
        exclude_ticket = None
    else:
        t = TicketMaster.objects.filter(ticket_id=pk).first()
        if not t:
            return Response({"error": "Ticket not found"}, status=404)
        project_id = t.project_id
        exclude_ticket = t.ticket_id

    proj = ProjectMaster.objects.filter(project_id=project_id).first()
    if not proj:
        return Response({"error": "Project not found"}, status=404)

    info = _check_project_budget(project_id, 0, exclude_ticket_id=exclude_ticket)
    return Response({
        "projectId": str(project_id),
        "projectBudgetMinutes": info["projectBudget"],
        "usedMinutes": info.get("usedMinutes", 0),
        "remainingMinutes": info["remainingMinutes"],
        "budgetNotSet": info["budgetNotSet"],
    })


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def tickets_by_project(request, project_id):
    qs = TicketMaster.objects.select_related("project__client", "status").filter(project_id=project_id)
    if request.GET.get("includeInactive") != "true":
        qs = qs.filter(is_active=True)
    rows = [serialize_ticket(t) for t in qs.order_by("ticket_name")]
    return Response({"tickets": rows, "count": len(rows)})


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def tickets_list_create(request):
    if request.method == "GET":
        qs = TicketMaster.objects.select_related("project__client", "status").all()
        if request.GET.get("isActive") in ("true", "false"):
            qs = qs.filter(is_active=(request.GET.get("isActive") == "true"))
        project_id = request.GET.get("projectId")
        if project_id and is_valid_uuid(project_id):
            qs = qs.filter(project_id=project_id)
        search = request.GET.get("search")
        if search:
            qs = qs.filter(Q(ticket_name__icontains=search) | Q(zoho_crm_code__icontains=search))
        rows = [serialize_ticket(t) for t in qs.order_by("-is_active", "ticket_name")]
        return Response({"tickets": rows, "count": len(rows)})

    if _role(request) not in ("ADMIN", "MANAGER"):
        return Response({"error": "Forbidden"}, status=403)

    d = request.data
    name = (d.get("ticket_name") or d.get("ticketName") or "").strip()
    project_id = d.get("project_id") or d.get("projectId")
    if not name or not project_id:
        return Response({"error": "ticketName and projectId are required"}, status=400)
    proj = ProjectMaster.objects.filter(project_id=project_id).first()
    if not proj:
        return Response({"error": "Project not found"}, status=404)

    zc = (d.get("zoho_crm_code") or d.get("zohoCrmCode") or "").strip() or None
    if zc and TicketMaster.objects.filter(zoho_crm_code__iexact=zc).exists():
        return Response({"error": "Zoho CRM Code already exists"}, status=409)

    est = parse_hours_or_minutes_input(d.get("estimated_hours") if "estimated_hours" in d else d.get("estimatedHours"))
    app = parse_hours_or_minutes_input(d.get("approved_hours") if "approved_hours" in d else d.get("approvedHours"))
    bill = parse_hours_or_minutes_input(d.get("billable_hours") if "billable_hours" in d else d.get("billableHours"))
    if app == 0 and est > 0 and "approved_hours" not in d and "approvedHours" not in d:
        app = est
    if bill > app:
        return Response({"error": "Billable Minutes cannot exceed Approved Minutes"}, status=400)

    budget = _check_project_budget(proj.project_id, bill)
    if not budget["budgetNotSet"] and not budget["allowed"]:
        return Response({"error": "Billable hours exceed project budget", "remainingMinutes": budget["remainingMinutes"]}, status=400)

    t = TicketMaster.objects.create(
        ticket_name=name,
        zoho_crm_code=zc,
        project=proj,
        status=_resolve_ticket_status(d.get("status") or d.get("statusId")),
        estimated_hours=est,
        approved_hours=app,
        billable_hours=bill,
        start_date=d.get("start_date") or d.get("startDate") or None,
        end_date=d.get("end_date") or d.get("endDate") or None,
        description=d.get("description") or "",
    )
    record_audit(request, "CREATE_TICKET", "Ticket", entity_id=t.ticket_id)
    return Response({"message": "Ticket created successfully", "ticket": serialize_ticket(t)}, status=201)


@api_view(["GET", "PUT", "PATCH", "DELETE"])
@permission_classes([IsAuthenticated])
def ticket_detail(request, pk):
    t = TicketMaster.objects.select_related("project__client", "status").filter(ticket_id=pk).first()
    if not t:
        return Response({"error": "Ticket not found"}, status=404)

    if request.method == "GET":
        return Response({"ticket": serialize_ticket(t)})

    role = _role(request)
    if role not in ("ADMIN", "MANAGER"):
        return Response({"error": "Forbidden"}, status=403)

    if request.method in ("PUT", "PATCH"):
        d = request.data
        est = parse_hours_or_minutes_input(d.get("estimated_hours") if "estimated_hours" in d else d.get("estimatedHours")) if ("estimated_hours" in d or "estimatedHours" in d) else t.estimated_hours
        app = parse_hours_or_minutes_input(d.get("approved_hours") if "approved_hours" in d else d.get("approvedHours")) if ("approved_hours" in d or "approvedHours" in d) else t.approved_hours
        bill = parse_hours_or_minutes_input(d.get("billable_hours") if "billable_hours" in d else d.get("billableHours")) if ("billable_hours" in d or "billableHours" in d) else t.billable_hours

        if app > est:
            return Response({"error": "Approved Minutes cannot exceed Estimated Minutes"}, status=400)
        if bill > app:
            return Response({"error": "Billable Minutes cannot exceed Approved Minutes"}, status=400)

        # If MANAGER tries changing hours on a ticket, create approval request if requested or apply if allowed
        if role == "MANAGER" and (
            est != t.estimated_hours or app != t.approved_hours or bill != t.billable_hours
        ) and d.get("requestApproval") is True:
            TicketHoursUpdateHistory.objects.create(
                ticket=t,
                requested_by=request.user.employee,
                old_estimated_hours=t.estimated_hours,
                new_estimated_hours=est,
                old_approved_hours=t.approved_hours,
                new_approved_hours=app,
                old_billable_hours=t.billable_hours,
                new_billable_hours=bill,
                reason=d.get("reason") or "Manager requested hours adjustment",
                status="PENDING",
            )
            return Response({"message": "Hours update request submitted for Admin approval", "ticket": serialize_ticket(t)})

        if ("billable_hours" in d or "billableHours" in d) and role == "ADMIN":
            budget = _check_project_budget(t.project_id, bill, exclude_ticket_id=t.ticket_id)
            if not budget["budgetNotSet"] and not budget["allowed"]:
                rem = budget["remainingMinutes"]
                return Response({
                    "error": f"Billable hours exceed project budget. Remaining budget: {rem // 60}:{rem % 60:02d}",
                    "remainingMinutes": rem,
                    "projectBudgetMinutes": budget["projectBudget"],
                }, status=400)

        if "ticket_name" in d or "ticketName" in d:
            t.ticket_name = (d.get("ticket_name") or d.get("ticketName") or t.ticket_name).strip()
        if "zoho_crm_code" in d or "zohoCrmCode" in d:
            zc = (d.get("zoho_crm_code") or d.get("zohoCrmCode") or "").strip() or None
            if zc and TicketMaster.objects.filter(zoho_crm_code__iexact=zc).exclude(ticket_id=t.ticket_id).exists():
                return Response({"error": "Zoho CRM Code already exists"}, status=409)
            t.zoho_crm_code = zc
        if "status" in d or "statusId" in d:
            st = _resolve_ticket_status(d.get("status") if "status" in d else d.get("statusId"))
            if st:
                t.status = st
        if "description" in d:
            t.description = d["description"]
        if "start_date" in d or "startDate" in d:
            t.start_date = d.get("start_date") or d.get("startDate") or None
        if "end_date" in d or "endDate" in d:
            t.end_date = d.get("end_date") or d.get("endDate") or None
        if "is_active" in d or "isActive" in d:
            t.is_active = bool(d.get("is_active") if "is_active" in d else d.get("isActive"))

        t.estimated_hours = est
        t.approved_hours = app
        t.billable_hours = bill
        t.save()
        return Response({"message": "Ticket updated successfully", "ticket": serialize_ticket(t)})

    t.is_active = False
    t.save(update_fields=["is_active", "updated_at"])
    return Response({"message": "Ticket deactivated successfully", "ticket": serialize_ticket(t)})


@api_view(["PATCH", "POST"])
@permission_classes([IsAdminOrManager])
def ticket_reactivate(request, pk):
    t = TicketMaster.objects.filter(ticket_id=pk).first()
    if not t:
        return Response({"error": "Ticket not found"}, status=404)
    t.is_active = True
    t.save(update_fields=["is_active", "updated_at"])
    return Response({"message": "Ticket reactivated successfully", "ticket": serialize_ticket(t)})
