from django.db import transaction
from django.db.models import Sum, Q
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from config.permissions import IsAdmin, IsAdminOrManager, _role
from config.utils import parse_hours_or_minutes_input, minutes_to_hhmm, minutes_to_readable, iso_date, iso_dt, is_valid_uuid
from accounts.models import Employee
from projects.models import (
    ProjectMaster,
    ProjectAssignment,
    ProjectManagerAssignment,
    TicketMaster,
    TicketAssignment,
    TicketManagerScope,
)
from projects.views_core import serialize_project, serialize_ticket
from projects.recalculation_helper import recalculate_assignment_entries


def _serialize_ticket_assignment(ta: TicketAssignment):
    return {
        "ticket_assignments_id": str(ta.ticket_assignments_id),
        "id": str(ta.ticket_assignments_id),
        "ticket_id": str(ta.ticket_id),
        "ticket_name": ta.ticket.ticket_name if ta.ticket else None,
        "project_id": str(ta.project_id),
        "project_name": ta.project.project_name if ta.project else None,
        "client_id": str(ta.client_id) if ta.client_id else None,
        "employee_id": str(ta.employee_id),
        "employee_code": ta.employee.employee_code,
        "employee_name": ta.employee.full_name,
        "first_name": ta.employee.first_name,
        "last_name": ta.employee.last_name,
        "email": ta.employee.email,
        "designation": ta.employee.designation,
        "role": ta.employee.role.name if ta.employee.role else None,
        "assigned_by": str(ta.assigned_by_id) if ta.assigned_by_id else None,
        "billable_hours": int(ta.billable_hours or 0),
        "billable_hours_hhmm": minutes_to_hhmm(ta.billable_hours or 0),
        "billable_hours_readable": minutes_to_readable(ta.billable_hours or 0),
        "assign_start_date": iso_date(ta.assign_start_date),
        "assign_end_date": iso_date(ta.assign_end_date),
        "is_active": ta.is_active,
        "created_at": iso_dt(ta.created_at),
    }


def _serialize_manager_scope(tms: TicketManagerScope):
    return {
        "id": str(tms.id),
        "scope_id": str(tms.id),
        "ticket_id": str(tms.ticket_id),
        "ticket_name": tms.ticket.ticket_name if tms.ticket else None,
        "project_id": str(tms.project_id),
        "project_name": tms.project.project_name if tms.project else None,
        "manager_id": str(tms.manager_id),
        "employee_id": str(tms.manager_id),
        "manager_name": tms.manager.full_name,
        "first_name": tms.manager.first_name,
        "last_name": tms.manager.last_name,
        "employee_code": tms.manager.employee_code,
        "email": tms.manager.email,
        "billable_hours": int(tms.billable_hours or 0),
        "billable_hours_hhmm": minutes_to_hhmm(tms.billable_hours or 0),
        "billable_hours_readable": minutes_to_readable(tms.billable_hours or 0),
        "assign_start_date": iso_date(tms.assign_start_date),
        "assign_end_date": iso_date(tms.assign_end_date),
        "is_active": tms.is_active,
        "created_at": iso_dt(tms.created_at),
    }


# ============================================================
# PROJECT ASSIGNMENTS & ADMIN PROJECT ASSIGNMENTS
# ============================================================
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def project_assignments_all_with_tickets(request):
    projects = ProjectMaster.objects.select_related("client", "status").filter(is_active=True).order_by("project_name")
    data = []
    for p in projects:
        p_dict = serialize_project(p)
        tks = TicketMaster.objects.select_related("status", "project__client").filter(project=p, is_active=True)
        p_dict["tickets"] = [serialize_ticket(t) for t in tks]
        p_dict["activities"] = p_dict["tickets"]
        data.append(p_dict)
    return Response({"projects": data, "data": data})


@api_view(["POST"])
@permission_classes([IsAdmin])
def assign_managers_to_project(request):
    d = request.data
    project_id = d.get("projectId") or d.get("project_id")
    project_ids = d.get("projectIds") or d.get("project_ids") or ([project_id] if project_id else [])
    manager_ids = d.get("managerIds") or d.get("manager_ids") or []
    if d.get("managerId"):
        manager_ids = [d.get("managerId")]

    if not project_ids or not manager_ids:
        return Response({"error": "projectIds and managerIds are required"}, status=400)

    created = []
    with transaction.atomic():
        for pid in project_ids:
            proj = ProjectMaster.objects.filter(project_id=pid).first()
            if not proj:
                continue
            for mid in manager_ids:
                mgr = Employee.objects.filter(employee_id=mid).first()
                if not mgr:
                    continue
                obj, _ = ProjectManagerAssignment.objects.update_or_create(
                    project=proj,
                    manager=mgr,
                    defaults={"assigned_by": request.user.employee, "is_active": True},
                )
                created.append({"id": str(obj.id), "project_id": str(proj.project_id), "manager_id": str(mgr.employee_id)})

    return Response({"message": "Managers assigned successfully", "assignments": created}, status=201)


@api_view(["POST"])
@permission_classes([IsAdminOrManager])
def assign_tickets_under_project(request):
    d = request.data
    project_id = d.get("projectId") or d.get("project_id")
    ticket_ids = d.get("ticketIds") or d.get("ticket_ids") or []
    manager_id = d.get("managerId") or d.get("manager_id")
    manager_ids = d.get("managerIds") or ([manager_id] if manager_id else [])
    bill_mins = parse_hours_or_minutes_input(d.get("billableHours") or d.get("billable_hours") or 0)

    created = []
    with transaction.atomic():
        for tid in ticket_ids:
            tkt = TicketMaster.objects.select_related("project__client").filter(ticket_id=tid).first()
            if not tkt:
                continue
            proj = tkt.project
            for mid in manager_ids:
                mgr = Employee.objects.filter(employee_id=mid).first()
                if not mgr:
                    continue
                scope, _ = TicketManagerScope.objects.update_or_create(
                    ticket=tkt,
                    manager=mgr,
                    defaults={
                        "project": proj,
                        "client": proj.client if proj else None,
                        "assigned_by": request.user.employee,
                        "billable_hours": bill_mins,
                        "assign_start_date": d.get("assignStartDate") or None,
                        "assign_end_date": d.get("assignEndDate") or None,
                        "is_active": True,
                    },
                )
                created.append(_serialize_manager_scope(scope))
    return Response({"message": "Tickets assigned successfully", "assignments": created}, status=201)


@api_view(["GET", "DELETE"])
@permission_classes([IsAuthenticated])
def project_assignment_by_id(request, pk):
    if request.method == "GET":
        # pk could be projectId
        mgrs = ProjectManagerAssignment.objects.select_related("manager", "project").filter(
            project_id=pk, is_active=True
        )
        scopes = TicketManagerScope.objects.select_related("manager", "ticket", "project").filter(
            project_id=pk, is_active=True
        )
        emp_asgns = TicketAssignment.objects.select_related("employee__role", "ticket", "project").filter(
            project_id=pk, is_active=True
        )
        return Response({
            "projectId": pk,
            "managers": [
                {
                    "id": str(m.id),
                    "project_manager_assignment_id": str(m.id),
                    "manager_id": str(m.manager_id),
                    "manager_name": m.manager.full_name,
                    "email": m.manager.email,
                }
                for m in mgrs
            ],
            "managerScopes": [_serialize_manager_scope(s) for s in scopes],
            "employeeAssignments": [_serialize_ticket_assignment(e) for e in emp_asgns],
            "assignments": [
                {"id": str(m.id), "manager_id": str(m.manager_id), "manager_name": m.manager.full_name}
                for m in mgrs
            ],
        })

    if _role(request) not in ("ADMIN", "MANAGER"):
        return Response({"error": "Forbidden"}, status=403)
    deleted, _ = ProjectManagerAssignment.objects.filter(id=pk).delete()
    if not deleted:
        deleted, _ = ProjectAssignment.objects.filter(id=pk).delete()
    return Response({"message": "Project assignment removed"})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def project_manager_tickets(request, project_id, manager_id):
    scopes = TicketManagerScope.objects.select_related("ticket", "manager", "project").filter(
        project_id=project_id, manager_id=manager_id, is_active=True
    )
    return Response({"tickets": [_serialize_manager_scope(s) for s in scopes]})


@api_view(["DELETE"])
@permission_classes([IsAdminOrManager])
def delete_ticket_manager_assignment(request, ticket_id, manager_id):
    TicketManagerScope.objects.filter(ticket_id=ticket_id, manager_id=manager_id).update(is_active=False)
    return Response({"message": "Ticket manager assignment removed"})


@api_view(["DELETE"])
@permission_classes([IsAdmin])
def delete_project_manager_assignment(request, project_id, manager_id):
    ProjectManagerAssignment.objects.filter(project_id=project_id, manager_id=manager_id).delete()
    TicketManagerScope.objects.filter(project_id=project_id, manager_id=manager_id).update(is_active=False)
    return Response({"message": "Manager removed from project"})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def manager_assigned_projects(request, manager_id):
    pm_ids = ProjectManagerAssignment.objects.filter(manager_id=manager_id, is_active=True).values_list(
        "project_id", flat=True
    )
    projs = ProjectMaster.objects.select_related("client", "status").filter(project_id__in=pm_ids, is_active=True)
    return Response({"projects": [serialize_project(p) for p in projs]})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def manager_projects_with_tickets(request, manager_id):
    pm_ids = list(
        ProjectManagerAssignment.objects.filter(manager_id=manager_id, is_active=True).values_list(
            "project_id", flat=True
        )
    )
    scope_proj_ids = list(
        TicketManagerScope.objects.filter(manager_id=manager_id, is_active=True).values_list("project_id", flat=True)
    )
    all_pids = set(pm_ids) | set(scope_proj_ids)
    projs = ProjectMaster.objects.select_related("client", "status").filter(project_id__in=all_pids, is_active=True)
    out = []
    for p in projs:
        pd = serialize_project(p)
        tks = TicketMaster.objects.select_related("status", "project__client").filter(project=p, is_active=True)
        pd["tickets"] = [serialize_ticket(t) for t in tks]
        pd["activities"] = pd["tickets"]
        out.append(pd)
    return Response({"projects": out, "data": out})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def employee_assigned_projects(request, employee_id):
    ta_pids = set(
        TicketAssignment.objects.filter(employee_id=employee_id, is_active=True).values_list("project_id", flat=True)
    )
    pm_pids = set(
        ProjectManagerAssignment.objects.filter(manager_id=employee_id, is_active=True).values_list(
            "project_id", flat=True
        )
    )
    pa_pids = set(
        ProjectAssignment.objects.filter(employee_id=employee_id, is_active=True).values_list("project_id", flat=True)
    )
    projs = ProjectMaster.objects.select_related("client", "status").filter(
        project_id__in=(ta_pids | pm_pids | pa_pids), is_active=True
    )
    return Response({"projects": [serialize_project(p) for p in projs]})


# Admin Project Assignment endpoints
@api_view(["GET"])
@permission_classes([IsAdminOrManager])
def admin_pa_projects(request):
    projs = ProjectMaster.objects.select_related("client", "status").filter(is_active=True).order_by("project_name")
    return Response({"projects": [serialize_project(p) for p in projs]})


@api_view(["GET"])
@permission_classes([IsAdminOrManager])
def admin_pa_all_assignments(request):
    mgrs = ProjectManagerAssignment.objects.select_related("project__client", "manager").filter(is_active=True)
    rows = [
        {
            "id": str(m.id),
            "project_manager_assignment_id": str(m.id),
            "project_id": str(m.project_id),
            "project_name": m.project.project_name,
            "client_name": m.project.client.client_name if m.project.client else None,
            "manager_id": str(m.manager_id),
            "manager_name": m.manager.full_name,
            "manager_email": m.manager.email,
            "assigned_at": iso_dt(m.assigned_at),
        }
        for m in mgrs
    ]
    return Response({"assignments": rows, "count": len(rows)})


@api_view(["GET"])
@permission_classes([IsAdminOrManager])
def admin_pa_manager_assignments(request, manager_id):
    mgrs = ProjectManagerAssignment.objects.select_related("project__client", "manager").filter(
        manager_id=manager_id, is_active=True
    )
    scopes = TicketManagerScope.objects.select_related("ticket", "project", "manager").filter(
        manager_id=manager_id, is_active=True
    )
    return Response({
        "projects": [serialize_project(m.project) for m in mgrs],
        "ticketScopes": [_serialize_manager_scope(s) for s in scopes],
    })


# ============================================================
# TICKET ASSIGNMENTS (ADMIN + MANAGER)
# ============================================================
@api_view(["GET"])
@permission_classes([IsAdminOrManager])
def ticket_assignments_all_assignees(request):
    qs = Employee.objects.select_related("role", "department").filter(is_active=True).order_by("first_name", "last_name")
    rows = [
        {
            "employee_id": str(e.employee_id),
            "id": str(e.employee_id),
            "employee_code": e.employee_code,
            "first_name": e.first_name,
            "last_name": e.last_name,
            "name": e.full_name,
            "email": e.email,
            "role": e.role.name if e.role else "EMPLOYEE",
            "designation": e.designation,
            "department": e.department.name if e.department else None,
        }
        for e in qs
    ]
    return Response({"assignees": rows, "employees": rows})


@api_view(["GET"])
@permission_classes([IsAdminOrManager])
def ticket_assignments_for_manager(request):
    uid = request.user.id
    role = _role(request)
    if role == "ADMIN":
        qs = Employee.objects.select_related("role", "department").filter(is_active=True)
    else:
        qs = Employee.objects.select_related("role", "department").filter(
            Q(module_manager_id=uid) | Q(reporting_manager_id=uid) | Q(employee_id=uid),
            is_active=True,
        )
    rows = [
        {
            "employee_id": str(e.employee_id),
            "id": str(e.employee_id),
            "employee_code": e.employee_code,
            "first_name": e.first_name,
            "last_name": e.last_name,
            "name": e.full_name,
            "email": e.email,
            "role": e.role.name if e.role else "EMPLOYEE",
            "designation": e.designation,
        }
        for e in qs.order_by("first_name", "last_name")
    ]
    return Response({"assignees": rows, "employees": rows})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def ticket_managers_list(request, ticket_id):
    scopes = TicketManagerScope.objects.select_related("manager", "ticket", "project").filter(
        ticket_id=ticket_id, is_active=True
    )
    rows = [_serialize_manager_scope(s) for s in scopes]
    return Response({"managers": rows, "scopes": rows})


def _remaining_ticket_minutes(ticket: TicketMaster, exclude_ta_id=None, exclude_scope_id=None):
    emp_qs = TicketAssignment.objects.filter(ticket=ticket, is_active=True)
    if exclude_ta_id:
        emp_qs = emp_qs.exclude(ticket_assignments_id=exclude_ta_id)
    mgr_qs = TicketManagerScope.objects.filter(ticket=ticket, is_active=True)
    if exclude_scope_id:
        mgr_qs = mgr_qs.exclude(id=exclude_scope_id)

    emp_mins = int(emp_qs.aggregate(s=Sum("billable_hours"))["s"] or 0)
    mgr_mins = int(mgr_qs.aggregate(s=Sum("billable_hours"))["s"] or 0)
    limit = int(ticket.billable_hours or 0)
    return limit, emp_mins, mgr_mins


@api_view(["POST"])
@permission_classes([IsAdminOrManager])
def assign_ticket_to_employee(request):
    d = request.data
    ticket_id = d.get("ticketId") or d.get("ticket_id")
    emp_ids = d.get("employeeIds") or d.get("employee_ids") or []
    if d.get("employeeId"):
        emp_ids = [d.get("employeeId")]
    if not ticket_id or not emp_ids:
        return Response({"error": "ticketId and employeeIds/employeeId are required"}, status=400)

    tkt = TicketMaster.objects.select_related("project__client").filter(ticket_id=ticket_id).first()
    if not tkt:
        return Response({"error": "Ticket not found"}, status=404)

    bill_mins = parse_hours_or_minutes_input(d.get("billableHours") or d.get("billable_hours") or 0)
    results = []
    with transaction.atomic():
        for eid in emp_ids:
            emp = Employee.objects.select_related("role").filter(employee_id=eid).first()
            if not emp:
                continue
            role_name = (emp.role.name if emp.role else "EMPLOYEE").upper()
            # Budget check when ticket limit > 0
            limit, emp_mins, mgr_mins = _remaining_ticket_minutes(tkt)
            if limit > 0 and bill_mins > 0 and (emp_mins + mgr_mins + bill_mins > limit):
                rem = max(0, limit - emp_mins - mgr_mins)
                return Response({
                    "error": "Total assigned hours exceed ticket billable hours",
                    "remainingMinutes": rem,
                    "remaining": minutes_to_hhmm(rem),
                }, status=400)

            if role_name == "MANAGER" and d.get("asManagerScope", False):
                scope, _ = TicketManagerScope.objects.update_or_create(
                    ticket=tkt,
                    manager=emp,
                    defaults={
                        "project": tkt.project,
                        "client": tkt.project.client if tkt.project else None,
                        "assigned_by": request.user.employee,
                        "billable_hours": bill_mins,
                        "assign_start_date": d.get("assignStartDate") or None,
                        "assign_end_date": d.get("assignEndDate") or None,
                        "is_active": True,
                    },
                )
                results.append(_serialize_manager_scope(scope))
            else:
                ta, _ = TicketAssignment.objects.update_or_create(
                    ticket=tkt,
                    employee=emp,
                    defaults={
                        "project": tkt.project,
                        "client": tkt.project.client if tkt.project else None,
                        "assigned_by": request.user.employee,
                        "billable_hours": bill_mins,
                        "assign_start_date": d.get("assignStartDate") or None,
                        "assign_end_date": d.get("assignEndDate") or None,
                        "is_active": True,
                    },
                )
                results.append(_serialize_ticket_assignment(ta))
    return Response({"message": "Ticket assigned successfully", "assignments": results}, status=201)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def ticket_assignments_by_ticket(request, ticket_id):
    tas = TicketAssignment.objects.select_related("employee__role", "ticket", "project").filter(
        ticket_id=ticket_id, is_active=True
    )
    rows = [_serialize_ticket_assignment(ta) for ta in tas]
    return Response({"assignments": rows, "count": len(rows)})


@api_view(["GET", "PATCH", "PUT", "DELETE"])
@permission_classes([IsAuthenticated])
def ticket_assignment_item(request, pk):
    if request.method == "GET":
        tas = TicketAssignment.objects.select_related("employee__role", "ticket", "project").filter(
            ticket_id=pk, is_active=True
        )
        rows = [_serialize_ticket_assignment(ta) for ta in tas]
        return Response({"assignments": rows, "count": len(rows)})

    if _role(request) not in ("ADMIN", "MANAGER"):
        return Response({"error": "Forbidden"}, status=403)
    ta = TicketAssignment.objects.select_related("ticket", "employee__role", "project").filter(
        ticket_assignments_id=pk
    ).first()
    if not ta:
        return Response({"error": "Ticket assignment not found"}, status=404)

    if request.method == "DELETE":
        ta.is_active = False
        ta.save(update_fields=["is_active", "updated_at"])
        return Response({"message": "Employee unassigned from ticket"})

    new_mins = parse_hours_or_minutes_input(
        request.data.get("billableHours") if "billableHours" in request.data else request.data.get("billable_hours")
    )
    limit, emp_mins, mgr_mins = _remaining_ticket_minutes(ta.ticket, exclude_ta_id=ta.ticket_assignments_id)
    if limit > 0 and (emp_mins + mgr_mins + new_mins > limit):
        rem = max(0, limit - emp_mins - mgr_mins)
        return Response({
            "error": "Total hours exceed ticket limit",
            "details": {"remaining": minutes_to_hhmm(rem), "requested": minutes_to_hhmm(new_mins)},
        }, status=400)

    ta.billable_hours = new_mins
    if "assignStartDate" in request.data:
        ta.assign_start_date = request.data.get("assignStartDate") or None
    if "assignEndDate" in request.data:
        ta.assign_end_date = request.data.get("assignEndDate") or None
    ta.save()
    recalc_count = recalculate_assignment_entries(str(ta.ticket_assignments_id), "employee")
    res = _serialize_ticket_assignment(ta)
    res["entriesRecalculated"] = recalc_count
    return Response({"message": "Assignment updated successfully", "assignment": res})


@api_view(["PATCH", "PUT", "DELETE"])
@permission_classes([IsAdminOrManager])
def ticket_manager_scope_item(request, scope_id):
    scope = TicketManagerScope.objects.select_related("ticket", "manager", "project").filter(id=scope_id).first()
    if not scope:
        return Response({"error": "Manager scope not found"}, status=404)

    if request.method == "DELETE":
        scope.is_active = False
        scope.save(update_fields=["is_active", "updated_at"])
        return Response({"message": "Manager scope removed"})

    new_mins = parse_hours_or_minutes_input(
        request.data.get("billableHours") if "billableHours" in request.data else request.data.get("billable_hours")
    )
    limit, emp_mins, mgr_mins = _remaining_ticket_minutes(scope.ticket, exclude_scope_id=scope.id)
    if limit > 0 and (emp_mins + mgr_mins + new_mins > limit):
        rem = max(0, limit - emp_mins - mgr_mins)
        return Response({
            "error": "Cannot update. Total hours would exceed ticket limit",
            "details": {"remaining": minutes_to_hhmm(rem), "requested": minutes_to_hhmm(new_mins)},
        }, status=400)

    scope.billable_hours = new_mins
    scope.save()
    recalc_count = recalculate_assignment_entries(str(scope.id), "manager")
    data = _serialize_manager_scope(scope)
    data["entriesRecalculated"] = recalc_count
    return Response({"message": "Manager hours updated successfully", "scope": data})


@api_view(["GET"])
@permission_classes([IsAdminOrManager])
def manager_team_employees(request, manager_id):
    qs = Employee.objects.select_related("role", "department").filter(is_active=True).order_by("first_name", "last_name")
    rows = [
        {
            "employee_id": str(e.employee_id),
            "id": str(e.employee_id),
            "employee_code": e.employee_code,
            "first_name": e.first_name,
            "last_name": e.last_name,
            "name": e.full_name,
            "email": e.email,
            "role": e.role.name if e.role else "EMPLOYEE",
            "designation": e.designation,
        }
        for e in qs
    ]
    return Response({"employees": rows, "assignees": rows})
