import csv
import io
import math
from collections import defaultdict
from django.db.models import Sum, Count, Q
from django.http import HttpResponse
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from config.permissions import IsAdmin, IsAdminOrManager, _role
from config.utils import iso_date, iso_dt, is_valid_uuid, round2
from accounts.models import Department, Employee
from projects.models import (
    ClientMaster,
    ProjectMaster,
    ProjectAssignment,
    ProjectManagerAssignment,
    TicketMaster,
    TicketAssignment,
    TicketManagerScope,
    TaskMaster,
)
from timesheets.models import TimesheetStatus, DailyTimesheetEntry


def _mins_to_hrs(val) -> float:
    v = float(val or 0)
    return round(v / 60.0, 2)


def _split_csv(raw):
    if not raw:
        return []
    return [s.strip() for s in str(raw).split(",") if s.strip()]


def _resolve_emp_ids(raw):
    vals = _split_csv(raw)
    if not vals:
        return []
    out = []
    for v in vals:
        if is_valid_uuid(v):
            out.append(v)
        else:
            e = Employee.objects.filter(employee_code__iexact=v).first()
            if e:
                out.append(str(e.employee_id))
    return out


def _resolve_proj_ids(raw):
    vals = _split_csv(raw)
    if not vals:
        return []
    out = []
    for v in vals:
        if is_valid_uuid(v):
            out.append(v)
        else:
            p = ProjectMaster.objects.filter(zoho_crm_code__iexact=v).first()
            if p:
                out.append(str(p.project_id))
    return out


def _resolve_ticket_ids(raw):
    vals = _split_csv(raw)
    if not vals:
        return []
    out = []
    for v in vals:
        if is_valid_uuid(v):
            out.append(v)
        else:
            t = TicketMaster.objects.filter(zoho_crm_code__iexact=v).first()
            if t:
                out.append(str(t.ticket_id))
    return out


def _get_manager_scope(caller_id):
    if not caller_id:
        return {"projectIds": [], "ticketIds": [], "employeeIds": []}

    p_ids = set(
        str(x)
        for x in ProjectManagerAssignment.objects.filter(manager_id=caller_id, is_active=True).values_list(
            "project_id", flat=True
        )
    )
    p_ids.update(
        str(x)
        for x in ProjectAssignment.objects.filter(manager_id=caller_id, is_active=True).values_list(
            "project_id", flat=True
        )
    )
    p_ids.update(
        str(x)
        for x in TicketAssignment.objects.filter(
            Q(employee_id=caller_id) | Q(assigned_by_id=caller_id) | Q(employee__module_manager_id=caller_id),
            is_active=True,
        ).values_list("project_id", flat=True)
    )
    p_ids.update(
        str(x)
        for x in DailyTimesheetEntry.objects.filter(manager_id=caller_id, project__isnull=False).values_list(
            "project_id", flat=True
        )
    )

    t_ids = set(
        str(x)
        for x in TicketMaster.objects.filter(project_id__in=p_ids, is_active=True).values_list(
            "ticket_id", flat=True
        )
    )
    t_ids.update(
        str(x)
        for x in TicketAssignment.objects.filter(
            Q(employee_id=caller_id) | Q(assigned_by_id=caller_id) | Q(employee__module_manager_id=caller_id),
            is_active=True,
        ).values_list("ticket_id", flat=True)
    )
    t_ids.update(
        str(x)
        for x in DailyTimesheetEntry.objects.filter(manager_id=caller_id, ticket__isnull=False).values_list(
            "ticket_id", flat=True
        )
    )

    e_ids = {str(caller_id)}
    e_ids.update(
        str(x)
        for x in Employee.objects.filter(module_manager_id=caller_id).values_list("employee_id", flat=True)
    )
    e_ids.update(
        str(x)
        for x in TicketAssignment.objects.filter(
            Q(project_id__in=p_ids) | Q(ticket_id__in=t_ids) | Q(assigned_by_id=caller_id),
            is_active=True,
        ).values_list("employee_id", flat=True)
    )
    e_ids.update(
        str(x)
        for x in DailyTimesheetEntry.objects.filter(
            Q(manager_id=caller_id) | Q(project_id__in=p_ids) | Q(ticket_id__in=t_ids)
        ).values_list("employee_id", flat=True)
    )
    return {
        "projectIds": list(p_ids),
        "ticketIds": list(t_ids),
        "employeeIds": list(e_ids),
    }


def _apply_dte_filters(request, qs, scope=None, caller_id=None, is_manager=False):
    g = request.GET
    emp_ids = _resolve_emp_ids(g.get("employeeIds") or g.get("employeeId"))
    if emp_ids:
        qs = qs.filter(employee_id__in=emp_ids)

    proj_ids = _resolve_proj_ids(g.get("projectIds") or g.get("projectId"))
    if proj_ids:
        qs = qs.filter(project_id__in=proj_ids)

    ticket_ids = _resolve_ticket_ids(g.get("ticketIds") or g.get("ticketId"))
    if ticket_ids:
        qs = qs.filter(ticket_id__in=ticket_ids)

    client_ids = [c for c in _split_csv(g.get("clientIds") or g.get("clientId")) if is_valid_uuid(c)]
    if client_ids:
        qs = qs.filter(client_id__in=client_ids)

    dept = g.get("departmentId")
    if dept:
        if str(dept).isdigit():
            qs = qs.filter(employee__department_id=int(dept))
        else:
            qs = qs.filter(employee__department__name__iexact=dept)

    status_f = g.get("status")
    if status_f and status_f != "All":
        qs = qs.filter(status__name__iexact=status_f)

    mgr_id = g.get("managerId")
    if mgr_id:
        res_m = _resolve_emp_ids(mgr_id)
        if res_m:
            qs = qs.filter(manager_id=res_m[0])

    from_date = g.get("fromDate") or g.get("startDate")
    to_date = g.get("toDate") or g.get("endDate")
    if from_date and not to_date:
        qs = qs.filter(entry_date=str(from_date).split("T")[0])
    elif from_date and to_date:
        qs = qs.filter(entry_date__gte=str(from_date).split("T")[0], entry_date__lte=str(to_date).split("T")[0])
    elif to_date:
        qs = qs.filter(entry_date__lte=str(to_date).split("T")[0])

    if is_manager and scope:
        qs = qs.filter(
            employee_id__in=scope["employeeIds"]
        ).filter(
            Q(project_id__in=scope["projectIds"])
            | Q(ticket_id__in=scope["ticketIds"])
            | Q(manager_id=caller_id)
            | Q(employee__module_manager_id=caller_id)
            | Q(employee_id=caller_id)
        )
    return qs


def _serialize_report_row(e: DailyTimesheetEntry):
    emp = e.employee
    pm = e.project
    cm = e.client
    tm = e.ticket
    mgr = e.manager
    tsk = e.task
    return {
        "entry_id": str(e.entry_id),
        "entry_date": iso_date(e.entry_date),
        "week_start_date": iso_date(e.week_start_date),
        "week_end_date": iso_date(e.week_end_date),
        "total_hours": _mins_to_hrs(e.total_hours),
        "billable_hours": _mins_to_hrs(e.billable_hours),
        "non_billable_hours": _mins_to_hrs(e.non_billable_hours),
        "ticket_number": e.ticket_number,
        "description": e.description,
        "submitted_at": iso_dt(e.submitted_at),
        "approved_at": iso_dt(e.approved_at),
        "rejected_at": iso_dt(e.rejected_at),
        "rejection_reason": e.rejection_reason,
        "created_at": iso_dt(e.created_at),
        "updated_at": iso_dt(e.updated_at),
        "status": e.status.name if e.status else "Draft",
        "employee_id": str(emp.employee_id),
        "employee_code": emp.employee_code,
        "employee_first_name": emp.first_name,
        "employee_last_name": emp.last_name,
        "employee_name": emp.full_name,
        "employee_email": emp.email,
        "employee_designation": emp.designation,
        "employee_department": emp.department.name if emp.department else None,
        "project_id": str(pm.project_id) if pm else None,
        "project_name": pm.project_name if pm else None,
        "project_code": pm.zoho_crm_code if pm else None,
        "project_status": pm.status.name if (pm and pm.status) else None,
        "client_id": str(cm.client_id) if cm else None,
        "client_name": cm.client_name if cm else None,
        "client_code": cm.client_code if cm else None,
        "ticket_id": str(tm.ticket_id) if tm else None,
        "ticket_name": tm.ticket_name if tm else None,
        "ticket_code": tm.zoho_crm_code if tm else None,
        "estimated_hours": tm.estimated_hours if tm else 0,
        "approved_hours": tm.approved_hours if tm else 0,
        "manager_id": str(mgr.employee_id) if mgr else None,
        "manager_first_name": mgr.first_name if mgr else None,
        "manager_last_name": mgr.last_name if mgr else None,
        "manager_name": mgr.full_name if mgr else "",
        "approved_by_name": e.approved_by.full_name if e.approved_by else "",
        "rejected_by_name": e.rejected_by.full_name if e.rejected_by else "",
        "task_name": tsk.task if tsk else None,
        "task_internal_project": tsk.internal_project if tsk else False,
        "task_department": tsk.department.name if (tsk and tsk.department) else None,
    }


# ============================================================
# LEGACY/GENERAL /api/reports/* ENDPOINTS
# ============================================================
@api_view(["GET"])
@permission_classes([IsAdmin])
def reports_admin_overview(request):
    start = request.GET.get("startDate")
    end = request.GET.get("endDate")
    if not start or not end:
        return Response({"error": "Start date and end date are required"}, status=400)
    qs = DailyTimesheetEntry.objects.select_related(
        "employee__department", "project", "client", "task", "status"
    ).filter(entry_date__gte=start, entry_date__lte=end)

    dept_map = defaultdict(lambda: {"total_mins": 0, "emps": set(), "count": 0})
    proj_map = defaultdict(lambda: {"client_name": None, "total_mins": 0, "emps": set()})
    month_map = defaultdict(lambda: {"total_mins": 0, "emps": set(), "weeks": set()})
    status_map = defaultdict(lambda: {"count": 0, "total_mins": 0})
    act_map = defaultdict(lambda: {"total_mins": 0, "emps": set()})

    for e in qs:
        dname = e.employee.department.name if e.employee.department else "Unassigned"
        dept_map[dname]["total_mins"] += e.total_hours
        dept_map[dname]["emps"].add(e.employee_id)
        dept_map[dname]["count"] += 1

        pname = e.project.project_name if e.project else "Internal"
        cname = e.client.client_name if e.client else None
        proj_map[pname]["client_name"] = cname
        proj_map[pname]["total_mins"] += e.total_hours
        proj_map[pname]["emps"].add(e.employee_id)

        ym = e.entry_date.strftime("%Y-%m")
        month_map[ym]["total_mins"] += e.total_hours
        month_map[ym]["emps"].add(e.employee_id)
        month_map[ym]["weeks"].add((e.employee_id, e.week_start_date))

        sname = e.status.name if e.status else "Draft"
        status_map[sname]["count"] += 1
        status_map[sname]["total_mins"] += e.total_hours

        aname = e.task.task if e.task else "General"
        act_map[aname]["total_mins"] += e.total_hours
        act_map[aname]["emps"].add(e.employee_id)

    return Response({
        "departmentHours": [
            {
                "department": k,
                "total_hours": _mins_to_hrs(v["total_mins"]),
                "employee_count": len(v["emps"]),
                "avg_hours": round(_mins_to_hrs(v["total_mins"]) / max(1, v["count"]), 2),
            }
            for k, v in sorted(dept_map.items(), key=lambda x: -x[1]["total_mins"])
        ],
        "projectHours": [
            {
                "project_name": k,
                "client_name": v["client_name"],
                "total_hours": _mins_to_hrs(v["total_mins"]),
                "employee_count": len(v["emps"]),
            }
            for k, v in sorted(proj_map.items(), key=lambda x: -x[1]["total_mins"])[:10]
        ],
        "monthlyTrends": [
            {
                "month": k,
                "total_hours": _mins_to_hrs(v["total_mins"]),
                "active_employees": len(v["emps"]),
                "timesheets_submitted": len(v["weeks"]),
            }
            for k, v in sorted(month_map.items())
        ],
        "statusSummary": [
            {"status": k, "count": v["count"], "total_hours": _mins_to_hrs(v["total_mins"])}
            for k, v in status_map.items()
        ],
        "topPerformers": [],
        "activityBreakdown": [
            {"activity_name": k, "total_hours": _mins_to_hrs(v["total_mins"]), "employee_count": len(v["emps"])}
            for k, v in sorted(act_map.items(), key=lambda x: -x[1]["total_mins"])
        ],
    })


@api_view(["GET"])
@permission_classes([IsAdminOrManager])
def reports_manager_team(request):
    start = request.GET.get("startDate")
    end = request.GET.get("endDate")
    if not start or not end:
        return Response({"error": "Start date and end date are required"}, status=400)
    team = Employee.objects.select_related("department").filter(
        Q(module_manager_id=request.user.id) | Q(reporting_manager_id=request.user.id),
        is_active=True,
    )
    entries = DailyTimesheetEntry.objects.select_related("project", "client", "status").filter(
        employee__in=team, entry_date__gte=start, entry_date__lte=end
    )
    by_emp = defaultdict(list)
    for e in entries:
        by_emp[e.employee_id].append(e)

    team_data = []
    for emp in team:
        rows = by_emp[emp.employee_id]
        tot = sum(r.total_hours for r in rows)
        team_data.append({
            "employee_id": str(emp.employee_id),
            "employee_name": emp.full_name,
            "department": emp.department.name if emp.department else None,
            "designation": emp.designation,
            "total_timesheets": len({r.week_start_date for r in rows}),
            "approved_count": sum(1 for r in rows if "Approved" in r.status.name),
            "pending_count": sum(1 for r in rows if r.status.name == "Submitted"),
            "rejected_count": sum(1 for r in rows if "Rejected" in r.status.name),
            "total_hours": _mins_to_hrs(tot),
            "avg_daily_hours": round(_mins_to_hrs(tot) / max(1, len({r.entry_date for r in rows})), 2),
        })

    return Response({
        "teamData": team_data,
        "projectDistribution": [],
        "weeklyTrends": [],
        "pendingApprovals": [],
    })


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def reports_employee_summary(request):
    start = request.GET.get("startDate")
    end = request.GET.get("endDate")
    if not start or not end:
        return Response({"error": "Start date and end date are required"}, status=400)
    qs = DailyTimesheetEntry.objects.select_related("project", "client", "task", "status").filter(
        employee_id=request.user.id, entry_date__gte=start, entry_date__lte=end
    )
    tot_mins = int(qs.aggregate(s=Sum("total_hours"))["s"] or 0)
    days = qs.values("entry_date").distinct().count()
    return Response({
        "projectHours": [],
        "dailyHours": [],
        "timesheetStatus": [],
        "activityBreakdown": [],
        "summary": {
            "total_timesheets": qs.values("week_start_date").distinct().count(),
            "total_hours": _mins_to_hrs(tot_mins),
            "avg_hours": round(_mins_to_hrs(tot_mins) / max(1, days), 2),
            "days_worked": days,
        },
    })


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def reports_export(request):
    rtype = request.GET.get("type", "summary")
    start = request.GET.get("startDate")
    end = request.GET.get("endDate")
    if not start or not end:
        return Response({"error": "Type, start date, and end date are required"}, status=400)
    qs = DailyTimesheetEntry.objects.select_related("employee__department", "project", "client", "task", "status").filter(
        entry_date__gte=start, entry_date__lte=end
    )
    if _role(request) == "EMPLOYEE":
        qs = qs.filter(employee_id=request.user.id)
    elif _role(request) == "MANAGER":
        scope = _get_manager_scope(request.user.id)
        qs = qs.filter(employee_id__in=scope["employeeIds"])
    rows = [_serialize_report_row(e) for e in qs[:500]]
    return Response({"reportType": rtype, "startDate": start, "endDate": end, "data": rows, "count": len(rows)})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def reports_utilization(request):
    start = request.GET.get("startDate")
    end = request.GET.get("endDate")
    if not start or not end:
        return Response({"error": "Start date and end date are required"}, status=400)
    qs = DailyTimesheetEntry.objects.select_related("employee__department").filter(
        entry_date__gte=start, entry_date__lte=end
    )
    if _role(request) == "EMPLOYEE":
        qs = qs.filter(employee_id=request.user.id)
    by_emp = defaultdict(list)
    for e in qs:
        by_emp[e.employee].append(e)
    data = []
    for emp, rows in by_emp.items():
        hrs = _mins_to_hrs(sum(r.total_hours for r in rows))
        days = len({r.entry_date for r in rows})
        util = round((hrs / max(1.0, days * 8.0)) * 100.0, 2)
        data.append({
            "employee_id": str(emp.employee_id),
            "employee_name": emp.full_name,
            "department": emp.department.name if emp.department else None,
            "designation": emp.designation,
            "days_worked": days,
            "total_hours": hrs,
            "utilization_percentage": util,
        })
    return Response({"startDate": start, "endDate": end, "data": data})


# ============================================================
# /api/timesheet-report/* ENDPOINTS
# ============================================================
@api_view(["GET"])
@permission_classes([IsAdminOrManager])
def ts_report_filter_options(request):
    role = _role(request)
    is_mgr = role == "MANAGER"
    scope = _get_manager_scope(request.user.id) if is_mgr else None

    emp_qs = Employee.objects.select_related("department").all().order_by("-is_active", "first_name", "last_name")
    proj_qs = ProjectMaster.objects.select_related("status", "client").all().order_by("-is_active", "project_name")
    tkt_qs = TicketMaster.objects.select_related("project__client").all().order_by("-is_active", "ticket_name")
    cli_qs = ClientMaster.objects.all().order_by("-is_active", "client_name")

    if is_mgr and scope:
        emp_qs = emp_qs.filter(employee_id__in=scope["employeeIds"])
        proj_qs = proj_qs.filter(project_id__in=scope["projectIds"])
        tkt_qs = tkt_qs.filter(Q(ticket_id__in=scope["ticketIds"]) | Q(project_id__in=scope["projectIds"]))
        cli_ids = [p.client_id for p in proj_qs if p.client_id]
        cli_qs = cli_qs.filter(client_id__in=cli_ids)

    return Response({
        "employees": [
            {
                "id": str(e.employee_id),
                "code": e.employee_code,
                "name": e.full_name,
                "designation": e.designation,
                "department": e.department.name if e.department else None,
                "is_active": e.is_active,
            }
            for e in emp_qs
        ],
        "projects": [
            {
                "id": str(p.project_id),
                "name": p.project_name,
                "code": p.zoho_crm_code,
                "status": p.status.name if p.status else None,
                "client_name": p.client.client_name if p.client else None,
                "is_active": p.is_active,
            }
            for p in proj_qs
        ],
        "tickets": [
            {
                "id": str(t.ticket_id),
                "name": t.ticket_name,
                "code": t.zoho_crm_code,
                "project_id": str(t.project_id),
                "project_name": t.project.project_name if t.project else None,
                "client_name": t.project.client.client_name if (t.project and t.project.client) else None,
                "is_active": t.is_active,
            }
            for t in tkt_qs
        ],
        "clients": [
            {"id": str(c.client_id), "name": c.client_name, "code": c.client_code, "is_active": c.is_active}
            for c in cli_qs
        ],
        "departments": [{"id": d.id, "name": d.name} for d in Department.objects.all().order_by("name")],
        "statuses": [{"id": s.id, "name": s.name} for s in TimesheetStatus.objects.all().order_by("id")],
        "managers": [
            {"id": str(m.employee_id), "name": m.full_name, "code": m.employee_code}
            for m in Employee.objects.filter(role__name__in=["MANAGER", "ADMIN"], is_active=True).order_by("first_name")
        ],
    })


@api_view(["GET"])
@permission_classes([IsAdminOrManager])
def ts_report_main(request):
    is_mgr = _role(request) == "MANAGER"
    scope = _get_manager_scope(request.user.id) if is_mgr else None
    qs = DailyTimesheetEntry.objects.select_related(
        "employee__department", "project__status", "client", "ticket", "manager", "task", "status", "approved_by", "rejected_by"
    ).all()
    qs = _apply_dte_filters(request, qs, scope=scope, caller_id=request.user.id, is_manager=is_mgr)

    sort_map = {
        "entry_date": "entry_date",
        "hours": "total_hours",
        "status": "status__name",
        "employee": "employee__first_name",
        "project": "project__project_name",
        "ticket": "ticket__ticket_name",
    }
    sort_col = sort_map.get(request.GET.get("sortBy", "entry_date"), "entry_date")
    sort_dir = request.GET.get("sortDir", "desc")
    order_field = sort_col if sort_dir == "asc" else f"-{sort_col}"
    qs = qs.order_by(order_field, "-created_at")

    all_rows = list(qs)
    total_count = len(all_rows)
    page = max(int(request.GET.get("page", 1) or 1), 1)
    page_size = min(max(int(request.GET.get("pageSize", 25) or 25), 1), 100)
    total_pages = max(1, math.ceil(total_count / page_size))
    offset = (page - 1) * page_size
    page_rows = all_rows[offset : offset + page_size]

    tot_hrs = _mins_to_hrs(sum(r.total_hours for r in all_rows))
    bill_hrs = _mins_to_hrs(sum(r.billable_hours for r in all_rows))
    nbill_hrs = _mins_to_hrs(sum(r.non_billable_hours for r in all_rows))
    work_days = len({r.entry_date for r in all_rows})

    status_counts = defaultdict(int)
    for r in all_rows:
        status_counts[r.status.name] += 1

    return Response({
        "data": [_serialize_report_row(r) for r in page_rows],
        "pagination": {
            "page": page,
            "pageSize": page_size,
            "totalCount": total_count,
            "totalPages": total_pages,
            "hasNextPage": page < total_pages,
            "hasPrevPage": page > 1,
        },
        "summary": {
            "totalEntries": total_count,
            "totalHours": tot_hrs,
            "billableHours": bill_hrs,
            "nonBillableHours": nbill_hrs,
            "totalEmployees": len({r.employee_id for r in all_rows}),
            "totalProjects": len({r.project_id for r in all_rows if r.project_id}),
            "totalTickets": len({r.ticket_id for r in all_rows if r.ticket_id}),
            "workingDays": work_days,
            "avgHoursPerDay": round(tot_hrs / work_days, 2) if work_days else 0,
            "statusBreakdown": {
                "draft": status_counts["Draft"],
                "submitted": status_counts["Submitted"],
                "managerApproved": status_counts["Manager_Approved"],
                "adminApproved": status_counts["Admin_Approved"],
                "approved": status_counts["Manager_Approved"] + status_counts["Admin_Approved"],
                "managerRejected": status_counts["Manager_Rejected"],
                "adminRejected": status_counts["Admin_Rejected"],
                "rejected": status_counts["Manager_Rejected"] + status_counts["Admin_Rejected"],
                "partiallyApproved": status_counts["Partially_Approved"],
            },
        },
    })


@api_view(["GET"])
@permission_classes([IsAdminOrManager])
def ts_report_grouped(request):
    is_mgr = _role(request) == "MANAGER"
    scope = _get_manager_scope(request.user.id) if is_mgr else None
    qs = DailyTimesheetEntry.objects.select_related(
        "employee__department", "project", "client", "ticket", "manager", "task", "status"
    ).all()
    qs = _apply_dte_filters(request, qs, scope=scope, caller_id=request.user.id, is_manager=is_mgr).order_by(
        "-entry_date", "created_at"
    )

    grouped = defaultdict(list)
    for e in qs:
        grouped[iso_date(e.entry_date)].append(_serialize_report_row(e))

    out = []
    for d_str, entries in sorted(grouped.items(), reverse=True):
        day_tot = round(sum(x["total_hours"] for x in entries), 2)
        day_bill = round(sum(x["billable_hours"] for x in entries), 2)
        day_nbill = round(sum(x["non_billable_hours"] for x in entries), 2)
        out.append({
            "date": d_str,
            "dayTotalHours": day_tot,
            "dayBillableHours": day_bill,
            "dayNonBillableHours": day_nbill,
            "dayEntryCount": len(entries),
            "dayEmployeeCount": len({x["employee_id"] for x in entries}),
            "isOvertime": day_tot > 8,
            "entries": entries,
        })
    return Response({"data": out})


@api_view(["GET"])
@permission_classes([IsAdminOrManager])
def ts_report_employee_summary(request):
    is_mgr = _role(request) == "MANAGER"
    scope = _get_manager_scope(request.user.id) if is_mgr else None
    emps = Employee.objects.select_related("department", "module_manager").filter(is_active=True)
    if is_mgr and scope:
        emps = emps.filter(employee_id__in=scope["employeeIds"])

    dte_qs = _apply_dte_filters(
        request,
        DailyTimesheetEntry.objects.select_related("status").all(),
        scope=scope,
        caller_id=request.user.id,
        is_manager=is_mgr,
    )
    by_emp = defaultdict(list)
    for e in dte_qs:
        by_emp[e.employee_id].append(e)

    out = []
    for emp in emps:
        rows = by_emp[emp.employee_id]
        tot = _mins_to_hrs(sum(r.total_hours for r in rows))
        bill = _mins_to_hrs(sum(r.billable_hours for r in rows))
        nbill = _mins_to_hrs(sum(r.non_billable_hours for r in rows))
        days = len({r.entry_date for r in rows})
        st_cnt = defaultdict(int)
        for r in rows:
            st_cnt[r.status.name] += 1
        out.append({
            "employee_id": str(emp.employee_id),
            "employee_code": emp.employee_code,
            "employee_name": emp.full_name,
            "employee_email": emp.email,
            "designation": emp.designation,
            "is_active": emp.is_active,
            "department": emp.department.name if emp.department else None,
            "manager_name": emp.module_manager.full_name if emp.module_manager else "",
            "total_entries": len(rows),
            "total_hours": tot,
            "billable_hours": bill,
            "non_billable_hours": nbill,
            "working_days": days,
            "total_projects": len({r.project_id for r in rows if r.project_id}),
            "total_tickets": len({r.ticket_id for r in rows if r.ticket_id}),
            "avg_hours_per_day": round(tot / days, 2) if days else 0,
            "draft_count": st_cnt["Draft"],
            "submitted_count": st_cnt["Submitted"],
            "approved_count": st_cnt["Manager_Approved"] + st_cnt["Admin_Approved"],
            "rejected_count": st_cnt["Manager_Rejected"] + st_cnt["Admin_Rejected"],
            "partial_count": st_cnt["Partially_Approved"],
            "locked_count": st_cnt["Locked"],
            "statusBreakdown": {
                "draft": st_cnt["Draft"],
                "submitted": st_cnt["Submitted"],
                "managerApproved": st_cnt["Manager_Approved"],
                "adminApproved": st_cnt["Admin_Approved"],
                "approved": st_cnt["Manager_Approved"] + st_cnt["Admin_Approved"],
                "rejected": st_cnt["Manager_Rejected"] + st_cnt["Admin_Rejected"],
                "partial": st_cnt["Partially_Approved"],
                "locked": st_cnt["Locked"],
            },
        })
    out.sort(key=lambda r: (-r["total_hours"], r["employee_name"]))
    return Response({"data": out})


@api_view(["GET"])
@permission_classes([IsAdminOrManager])
def ts_report_project_summary(request):
    is_mgr = _role(request) == "MANAGER"
    scope = _get_manager_scope(request.user.id) if is_mgr else None
    projs = ProjectMaster.objects.select_related("status", "client").filter(is_active=True)
    if is_mgr and scope:
        projs = projs.filter(project_id__in=scope["projectIds"])

    dte_qs = _apply_dte_filters(
        request,
        DailyTimesheetEntry.objects.select_related("status").all(),
        scope=scope,
        caller_id=request.user.id,
        is_manager=is_mgr,
    )
    by_proj = defaultdict(list)
    for e in dte_qs:
        if e.project_id:
            by_proj[e.project_id].append(e)

    out = []
    for p in projs:
        rows = by_proj[p.project_id]
        out.append({
            "project_id": str(p.project_id),
            "project_name": p.project_name,
            "project_code": p.zoho_crm_code,
            "project_status": p.status.name if p.status else None,
            "start_date": iso_date(p.start_date),
            "end_date": iso_date(p.end_date),
            "client_id": str(p.client_id) if p.client_id else None,
            "client_name": p.client.client_name if p.client else None,
            "client_code": p.client.client_code if p.client else None,
            "total_employees": len({r.employee_id for r in rows}),
            "total_tickets": len({r.ticket_id for r in rows if r.ticket_id}),
            "total_entries": len(rows),
            "total_hours": _mins_to_hrs(sum(r.total_hours for r in rows)),
            "billable_hours": _mins_to_hrs(sum(r.billable_hours for r in rows)),
            "non_billable_hours": _mins_to_hrs(sum(r.non_billable_hours for r in rows)),
            "working_days": len({r.entry_date for r in rows}),
            "approved_entries": sum(1 for r in rows if r.status.name in ("Manager_Approved", "Admin_Approved")),
            "rejected_entries": sum(1 for r in rows if r.status.name in ("Manager_Rejected", "Admin_Rejected")),
            "submitted_entries": sum(1 for r in rows if r.status.name == "Submitted"),
        })
    return Response({"data": out})


@api_view(["GET"])
@permission_classes([IsAdminOrManager])
def ts_report_ticket_summary(request):
    is_mgr = _role(request) == "MANAGER"
    scope = _get_manager_scope(request.user.id) if is_mgr else None
    tks = TicketMaster.objects.select_related("project__client").filter(is_active=True)
    if is_mgr and scope:
        tks = tks.filter(Q(ticket_id__in=scope["ticketIds"]) | Q(project_id__in=scope["projectIds"]))

    dte_qs = _apply_dte_filters(
        request,
        DailyTimesheetEntry.objects.select_related("status").all(),
        scope=scope,
        caller_id=request.user.id,
        is_manager=is_mgr,
    )
    by_tkt = defaultdict(list)
    for e in dte_qs:
        if e.ticket_id:
            by_tkt[e.ticket_id].append(e)

    out = []
    for t in tks:
        rows = by_tkt[t.ticket_id]
        logged_h = _mins_to_hrs(sum(r.total_hours for r in rows))
        est_h = _mins_to_hrs(t.estimated_hours)
        util = round((logged_h / est_h) * 100, 1) if est_h > 0 else None
        out.append({
            "ticket_id": str(t.ticket_id),
            "ticket_name": t.ticket_name,
            "ticket_code": t.zoho_crm_code,
            "estimated_hours": t.estimated_hours,
            "approved_hours": t.approved_hours,
            "project_id": str(t.project_id),
            "project_name": t.project.project_name if t.project else None,
            "project_code": t.project.zoho_crm_code if t.project else None,
            "client_name": t.project.client.client_name if (t.project and t.project.client) else None,
            "total_employees": len({r.employee_id for r in rows}),
            "total_entries": len(rows),
            "logged_hours": logged_h,
            "logged_billable_hours": _mins_to_hrs(sum(r.billable_hours for r in rows)),
            "logged_non_billable_hours": _mins_to_hrs(sum(r.non_billable_hours for r in rows)),
            "working_days": len({r.entry_date for r in rows}),
            "utilisation_pct": util,
        })
    return Response({"data": out})


@api_view(["GET"])
@permission_classes([IsAdminOrManager])
def ts_report_employee_billable(request):
    is_mgr = _role(request) == "MANAGER"
    scope = _get_manager_scope(request.user.id) if is_mgr else None
    dte_qs = _apply_dte_filters(
        request,
        DailyTimesheetEntry.objects.select_related("employee__department", "client", "task", "status").all(),
        scope=scope,
        caller_id=request.user.id,
        is_manager=is_mgr,
    )
    OFF_TASKS = {"official leave", "official saturday off", "official sunday off", "public holiday"}
    grouped = defaultdict(list)
    for e in dte_qs:
        cid = str(e.client_id) if e.client_id else ""
        cname = e.client.client_name if e.client else "(No Client)"
        grouped[(e.employee, cid, cname)].append(e)

    rows = []
    for (emp, cid, cname), entries in grouped.items():
        bill_m = sum(x.billable_hours for x in entries)
        nbill_m = sum(x.non_billable_hours for x in entries)
        self_study_m = sum(x.total_hours for x in entries if x.task and x.task.task.lower() == "self study")
        off_m = sum(x.total_hours for x in entries if x.task and x.task.task.lower() in OFF_TASKS)
        rows.append({
            "employee_id": str(emp.employee_id),
            "employee_code": emp.employee_code,
            "employee_name": emp.full_name,
            "designation": emp.designation,
            "department": emp.department.name if emp.department else None,
            "client_id": cid or None,
            "client_name": cname,
            "billable_hours": _mins_to_hrs(bill_m),
            "non_billable_hours": _mins_to_hrs(nbill_m),
            "self_study_hours": _mins_to_hrs(self_study_m),
            "official_off_hours": _mins_to_hrs(off_m),
            "billable_hours_mins": bill_m,
            "non_billable_hours_mins": nbill_m,
            "self_study_hours_mins": self_study_m,
            "official_off_hours_mins": off_m,
            "working_days": len({x.entry_date for x in entries}),
        })
    rows.sort(key=lambda r: (r["employee_name"], r["client_name"]))
    return Response({"data": rows, "total": len(rows)})


@api_view(["GET"])
@permission_classes([IsAdminOrManager])
def ts_report_header_preview(request):
    is_mgr = _role(request) == "MANAGER"
    scope = _get_manager_scope(request.user.id) if is_mgr else None
    dte_qs = _apply_dte_filters(
        request,
        DailyTimesheetEntry.objects.select_related("client", "project__status", "ticket__status").all(),
        scope=scope,
        caller_id=request.user.id,
        is_manager=is_mgr,
    )
    by_tkt = defaultdict(list)
    for e in dte_qs:
        if e.ticket_id:
            by_tkt[e.ticket_id].append(e)

    rows = []
    clients = ClientMaster.objects.filter(is_active=True).order_by("client_name")
    for c in clients:
        projs = ProjectMaster.objects.select_related("status").filter(client=c).order_by("project_name")
        if is_mgr and scope:
            projs = projs.filter(project_id__in=scope["projectIds"])
        if not projs.exists():
            rows.append({
                "client_id": str(c.client_id),
                "client_name": c.client_name,
                "project_name": "(No Project)",
                "project_status": "",
                "ticket_name": "",
                "ticket_code": "",
                "ticket_status": "",
                "ticket_description": "",
                "approved_hours_mins": 0,
                "billable_hours_mins": 0,
                "non_billable_hours_mins": 0,
            })
            continue
        for p in projs:
            tks = TicketMaster.objects.select_related("status").filter(project=p, is_active=True).order_by("ticket_name")
            if not tks.exists():
                rows.append({
                    "client_id": str(c.client_id),
                    "client_name": c.client_name,
                    "project_name": p.project_name,
                    "project_status": p.status.name if p.status else "",
                    "ticket_name": "",
                    "ticket_code": "",
                    "ticket_status": "",
                    "ticket_description": "",
                    "approved_hours_mins": 0,
                    "billable_hours_mins": 0,
                    "non_billable_hours_mins": 0,
                })
                continue
            for t in tks:
                entries = by_tkt[t.ticket_id]
                rows.append({
                    "client_id": str(c.client_id),
                    "client_name": c.client_name,
                    "project_name": p.project_name,
                    "project_status": p.status.name if p.status else "",
                    "ticket_name": t.ticket_name,
                    "ticket_code": t.zoho_crm_code or "",
                    "ticket_status": t.status.name if t.status else "",
                    "ticket_description": t.description or "",
                    "approved_hours_mins": int(t.approved_hours or 0),
                    "billable_hours_mins": sum(x.billable_hours for x in entries),
                    "non_billable_hours_mins": sum(x.non_billable_hours for x in entries),
                })

    return Response({"data": rows, "total": len(rows)})


@api_view(["GET"])
@permission_classes([IsAdminOrManager])
def ts_report_export(request):
    export_mode = request.GET.get("exportMode", "item")
    date_str = timezone.localdate().isoformat()
    wb = Workbook()

    header_fill = PatternFill("solid", fgColor="1E3A5F")
    sub_fill = PatternFill("solid", fgColor="2D5F8A")
    white_bold = Font(bold=True, color="FFFFFF", size=11, name="Calibri")
    thin = Side(style="thin", color="D0D7DE")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    if export_mode == "employee-billable":
        resp_data = ts_report_employee_billable(request._request).data
        rows = resp_data.get("data", [])
        ws = wb.active
        ws.title = "Employee Billable Report"
        ws.merge_cells("A1:I1")
        ws["A1"] = "Employee Billable Hours Report"
        ws["A1"].font = Font(bold=True, size=13, color="FFFFFF", name="Calibri")
        ws["A1"].fill = header_fill
        ws["A1"].alignment = Alignment(horizontal="center", vertical="middle")
        headers = [
            "Employee Code", "Employee Name", "Designation", "Department", "Client Name",
            "Billable Hours", "Non-Billable Hours", "Self Study Hours", "Official Off Days",
        ]
        ws.append(headers)
        for col in range(1, 10):
            c = ws.cell(row=2, column=col)
            c.font = white_bold
            c.fill = sub_fill
        for r in rows:
            ws.append([
                r["employee_code"], r["employee_name"], r["designation"] or "", r["department"] or "",
                r["client_name"], r["billable_hours"], r["non_billable_hours"], r["self_study_hours"], r["official_off_hours"],
            ])
        filename = f"EmployeeBillable_{date_str}.xlsx"
    elif export_mode == "header":
        resp_data = ts_report_header_preview(request._request).data
        rows = resp_data.get("data", [])
        ws = wb.active
        ws.title = "Header Report"
        headers = [
            "Client Name", "Project Name", "Project Status", "Ticket Name",
            "Ticket Code", "Ticket Status", "Approved Hours", "Billable Hours", "Non-Billable Hours",
        ]
        ws.append(headers)
        for col in range(1, 10):
            c = ws.cell(row=1, column=col)
            c.font = white_bold
            c.fill = header_fill
        for r in rows:
            ws.append([
                r["client_name"], r["project_name"], r["project_status"], r["ticket_name"],
                r["ticket_code"], r["ticket_status"],
                _mins_to_hrs(r["approved_hours_mins"]),
                _mins_to_hrs(r["billable_hours_mins"]),
                _mins_to_hrs(r["non_billable_hours_mins"]),
            ])
        filename = f"TimesheetHeaderReport_{date_str}.xlsx"
    else:
        is_mgr = _role(request) == "MANAGER"
        scope = _get_manager_scope(request.user.id) if is_mgr else None
        qs = _apply_dte_filters(
            request,
            DailyTimesheetEntry.objects.select_related(
                "employee__department", "project", "client", "ticket", "manager", "task", "status"
            ).all(),
            scope=scope,
            caller_id=request.user.id,
            is_manager=is_mgr,
        ).order_by("-entry_date")

        ws = wb.active
        ws.title = "Timesheet Report"
        headers = [
            "Date", "Emp Code", "Employee Name", "Designation", "Department", "Client",
            "Project", "Project Code", "Ticket", "Ticket Code", "Task",
            "Total Hours", "Billable Hours", "Non-Billable Hours", "Status",
            "Description", "Ticket #", "Manager", "Submitted At", "Approved At", "Rejection Reason",
        ]
        ws.append(headers)
        for col in range(1, len(headers) + 1):
            c = ws.cell(row=1, column=col)
            c.font = white_bold
            c.fill = header_fill
        for e in qs:
            r = _serialize_report_row(e)
            ws.append([
                r["entry_date"], r["employee_code"], r["employee_name"], r["employee_designation"] or "",
                r["employee_department"] or "", r["client_name"] or "", r["project_name"] or "", r["project_code"] or "",
                r["ticket_name"] or "", r["ticket_code"] or "", r["task_name"] or "",
                r["total_hours"], r["billable_hours"], r["non_billable_hours"],
                (r["status"] or "").replace("_", " "), r["description"] or "", r["ticket_number"] or "",
                r["manager_name"] or "", r["submitted_at"] or "", r["approved_at"] or "", r["rejection_reason"] or "",
            ])
        filename = f"TimesheetReport_{date_str}.xlsx"

    out_buf = io.BytesIO()
    wb.save(out_buf)
    resp = HttpResponse(
        out_buf.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    resp["Content-Disposition"] = f'attachment; filename="{filename}"'
    return resp
