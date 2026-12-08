import datetime
from collections import defaultdict
from django.db import transaction
from django.db.models import Sum, Q
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from config.permissions import IsAdmin, IsAdminOrManager, _role
from config.utils import hhmm_to_minutes, minutes_to_hhmm, minutes_to_readable, iso_date, iso_dt, is_valid_uuid
from accounts.models import Department, Employee
from core.models import Notification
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
from projects.recalculation_helper import (
    recalculate_assignment_entries,
    recalculate_ticket_entries,
    get_affected_entries_summary,
)
from timesheets.models import TimesheetStatus, DailyTimesheetEntry

INTERNAL_TICKET_CODE = "AIS_Internal_Billing_Ticket"
ACTIVE_BILLABLE_STATUSES = [
    "Draft",
    "Submitted",
    "Manager_Approved",
    "Admin_Approved",
    "Partially_Approved",
]


def get_ts_status(name: str) -> TimesheetStatus:
    st = TimesheetStatus.objects.filter(name__iexact=name).first()
    if not st:
        if "approved" in name.lower():
            st = TimesheetStatus.objects.filter(name="Admin_Approved").first() or TimesheetStatus.objects.filter(name__icontains="Approved").first()
        elif "rejected" in name.lower():
            st = TimesheetStatus.objects.filter(name="Admin_Rejected").first() or TimesheetStatus.objects.filter(name__icontains="Rejected").first()
    if not st:
        st, _ = TimesheetStatus.objects.get_or_create(name=name)
    return st


def serialize_entry(e: DailyTimesheetEntry):
    tot = int(e.total_hours or 0)
    bill = int(e.billable_hours or 0)
    nbill = int(e.non_billable_hours or 0)
    return {
        "entry_id": str(e.entry_id),
        "id": str(e.entry_id),
        "employee_id": str(e.employee_id),
        "employee_code": e.employee.employee_code if e.employee else None,
        "employee_name": e.employee.full_name if e.employee else None,
        "manager_id": str(e.manager_id) if e.manager_id else None,
        "manager_name": e.manager.full_name if e.manager else None,
        "client_id": str(e.client_id) if e.client_id else None,
        "client_name": e.client.client_name if e.client else None,
        "project_id": str(e.project_id) if e.project_id else None,
        "project_name": e.project.project_name if e.project else None,
        "project_code": e.project.zoho_crm_code if e.project else None,
        "ticket_id": str(e.ticket_id) if e.ticket_id else None,
        "ticket_name": e.ticket.ticket_name if e.ticket else None,
        "ticket_code": e.ticket.zoho_crm_code if e.ticket else None,
        "task_id": str(e.task_id) if e.task_id else None,
        "task_name": e.task.task if e.task else None,
        "ticket_assign_id": str(e.ticket_assign_id) if e.ticket_assign_id else None,
        "ticket_manager_assign_id": str(e.ticket_manager_assign_id) if e.ticket_manager_assign_id else None,
        "entry_date": iso_date(e.entry_date),
        "week_start_date": iso_date(e.week_start_date),
        "week_end_date": iso_date(e.week_end_date),
        "total_hours": tot,
        "billable_hours": bill,
        "non_billable_hours": nbill,
        "hours_logged": tot,
        "total_hours_hhmm": minutes_to_hhmm(tot),
        "billable_hours_hhmm": minutes_to_hhmm(bill),
        "non_billable_hours_hhmm": minutes_to_hhmm(nbill),
        "total_hours_readable": minutes_to_readable(tot),
        "description": e.description,
        "ticket_number": e.ticket_number,
        "status_id": e.status_id,
        "status": e.status.name if e.status else "Draft",
        "status_name": e.status.name if e.status else "Draft",
        "submitted_at": iso_dt(e.submitted_at),
        "approved_at": iso_dt(e.approved_at),
        "rejected_at": iso_dt(e.rejected_at),
        "rejection_reason": e.rejection_reason,
        "created_at": iso_dt(e.created_at),
        "updated_at": iso_dt(e.updated_at),
    }


def _assignment_remaining_minutes(assignment_id, assignment_type, exclude_entry_id=None):
    if assignment_type == "manager":
        scope = TicketManagerScope.objects.filter(id=assignment_id).first()
        max_bill = int(scope.billable_hours or 0) if scope else 0
        qs = DailyTimesheetEntry.objects.filter(
            ticket_manager_assign_id=assignment_id,
            status__name__in=ACTIVE_BILLABLE_STATUSES,
        )
    else:
        ta = TicketAssignment.objects.filter(ticket_assignments_id=assignment_id).first()
        max_bill = int(ta.billable_hours or 0) if ta else 0
        qs = DailyTimesheetEntry.objects.filter(
            ticket_assign_id=assignment_id,
            status__name__in=ACTIVE_BILLABLE_STATUSES,
        )
    if exclude_entry_id:
        qs = qs.exclude(entry_id=exclude_entry_id)
    used = int(qs.aggregate(total=Sum("billable_hours"))["total"] or 0)
    return max(0, max_bill - used), max_bill, used


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def ts_projects(request):
    uid = request.user.id
    role = _role(request)
    if role == "ADMIN":
        projs = ProjectMaster.objects.select_related("client", "status").filter(is_active=True)
    else:
        ta_p = set(TicketAssignment.objects.filter(employee_id=uid, is_active=True).values_list("project_id", flat=True))
        pm_p = set(ProjectManagerAssignment.objects.filter(manager_id=uid, is_active=True).values_list("project_id", flat=True))
        tms_p = set(TicketManagerScope.objects.filter(manager_id=uid, is_active=True).values_list("project_id", flat=True))
        pa_p = set(ProjectAssignment.objects.filter(employee_id=uid, is_active=True).values_list("project_id", flat=True))
        pids = ta_p | pm_p | tms_p | pa_p
        projs = ProjectMaster.objects.select_related("client", "status").filter(project_id__in=pids, is_active=True)

    rows = [
        {
            "project_id": str(p.project_id),
            "id": str(p.project_id),
            "project_name": p.project_name,
            "zoho_crm_code": p.zoho_crm_code,
            "client_id": str(p.client_id) if p.client_id else None,
            "client_name": p.client.client_name if p.client else None,
            "status": p.status.name if p.status else None,
        }
        for p in projs.order_by("project_name")
    ]
    return Response({"projects": rows, "count": len(rows)})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def ts_project_tickets(request, project_id):
    uid = request.user.id
    role = _role(request)
    if role == "ADMIN":
        tks = TicketMaster.objects.filter(project_id=project_id, is_active=True)
    else:
        ta_t = set(TicketAssignment.objects.filter(employee_id=uid, project_id=project_id, is_active=True).values_list("ticket_id", flat=True))
        tms_t = set(TicketManagerScope.objects.filter(manager_id=uid, project_id=project_id, is_active=True).values_list("ticket_id", flat=True))
        is_pm = ProjectManagerAssignment.objects.filter(manager_id=uid, project_id=project_id, is_active=True).exists()
        if is_pm:
            tks = TicketMaster.objects.filter(project_id=project_id, is_active=True)
        else:
            tks = TicketMaster.objects.filter(ticket_id__in=(ta_t | tms_t), is_active=True)

    rows = [
        {
            "ticket_id": str(t.ticket_id),
            "id": str(t.ticket_id),
            "ticket_name": t.ticket_name,
            "zoho_crm_code": t.zoho_crm_code,
            "project_id": str(t.project_id),
            "billable_hours": t.billable_hours,
        }
        for t in tks.order_by("ticket_name")
    ]
    return Response({"tickets": rows, "count": len(rows)})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def ts_my_tickets(request):
    uid = request.user.id
    rows = []
    seen = set()

    for ta in TicketAssignment.objects.select_related("ticket__status", "project__client", "assigned_by").filter(
        employee_id=uid, is_active=True, ticket__is_active=True
    ):
        rem, max_b, used_b = _assignment_remaining_minutes(ta.ticket_assignments_id, "employee")
        rows.append({
            "ticket_assignments_id": str(ta.ticket_assignments_id),
            "assignment_id": str(ta.ticket_assignments_id),
            "assignment_type": "employee",
            "ticket_id": str(ta.ticket_id),
            "ticket_name": ta.ticket.ticket_name,
            "zoho_crm_code": ta.ticket.zoho_crm_code,
            "ticket_status": ta.ticket.status.name if ta.ticket.status else "Open",
            "project_id": str(ta.project_id),
            "project_name": ta.project.project_name if ta.project else None,
            "client_id": str(ta.project.client_id) if (ta.project and ta.project.client_id) else None,
            "client_name": ta.project.client.client_name if (ta.project and ta.project.client) else None,
            "billable_hours": max_b,
            "used_billable_hours": used_b,
            "remaining_billable_hours": rem,
            "billable_hours_hhmm": minutes_to_hhmm(max_b),
            "remaining_billable_hhmm": minutes_to_hhmm(rem),
            "assign_start_date": iso_date(ta.assign_start_date),
            "assign_end_date": iso_date(ta.assign_end_date),
            "assigned_by_name": ta.assigned_by.full_name if ta.assigned_by else None,
        })
        seen.add(str(ta.ticket_id))

    for scope in TicketManagerScope.objects.select_related("ticket__status", "project__client", "assigned_by").filter(
        manager_id=uid, is_active=True, ticket__is_active=True
    ):
        rem, max_b, used_b = _assignment_remaining_minutes(scope.id, "manager")
        rows.append({
            "ticket_manager_assign_id": str(scope.id),
            "assignment_id": str(scope.id),
            "assignment_type": "manager",
            "ticket_id": str(scope.ticket_id),
            "ticket_name": scope.ticket.ticket_name,
            "zoho_crm_code": scope.ticket.zoho_crm_code,
            "ticket_status": scope.ticket.status.name if scope.ticket.status else "Open",
            "project_id": str(scope.project_id),
            "project_name": scope.project.project_name if scope.project else None,
            "client_id": str(scope.project.client_id) if (scope.project and scope.project.client_id) else None,
            "client_name": scope.project.client.client_name if (scope.project and scope.project.client) else None,
            "billable_hours": max_b,
            "used_billable_hours": used_b,
            "remaining_billable_hours": rem,
            "billable_hours_hhmm": minutes_to_hhmm(max_b),
            "remaining_billable_hhmm": minutes_to_hhmm(rem),
            "assign_start_date": iso_date(scope.assign_start_date),
            "assign_end_date": iso_date(scope.assign_end_date),
            "assigned_by_name": scope.assigned_by.full_name if scope.assigned_by else None,
        })

    return Response({"tickets": rows, "count": len(rows)})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def ts_departments(request):
    depts = [{"id": d.id, "name": d.name} for d in Department.objects.all().order_by("name")]
    return Response({"departments": depts})


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def ts_root(request):
    if request.method == "GET":
        qs = DailyTimesheetEntry.objects.select_related(
            "employee", "manager", "client", "project", "ticket", "task", "status"
        ).filter(employee_id=request.user.id)
        return Response({"entries": [serialize_entry(e) for e in qs[:200]]})

    # Create entry
    d = request.data
    emp = request.user.employee
    entry_date_str = d.get("entryDate") or d.get("entry_date")
    total_raw = d.get("totalHours") if "totalHours" in d else d.get("total_hours")
    if not total_raw and ("hours" in d):
        total_raw = d.get("hours")
    total_mins = hhmm_to_minutes(total_raw)
    if not entry_date_str or not total_mins or total_mins <= 0:
        return Response({"error": "Valid entryDate and positive totalHours are required"}, status=400)
    if total_mins > 24 * 60:
        return Response({"error": "Maximum 24:00 per entry"}, status=400)

    entry_date = datetime.date.fromisoformat(str(entry_date_str).split("T")[0])
    week_start_str = d.get("weekStartDate") or d.get("week_start_date")
    week_end_str = d.get("weekEndDate") or d.get("week_end_date")
    if week_start_str and week_end_str:
        w_start = datetime.date.fromisoformat(str(week_start_str).split("T")[0])
        w_end = datetime.date.fromisoformat(str(week_end_str).split("T")[0])
    else:
        w_start = entry_date - datetime.timedelta(days=entry_date.weekday())
        w_end = w_start + datetime.timedelta(days=6)

    daily_used = int(
        DailyTimesheetEntry.objects.filter(employee=emp, entry_date=entry_date).aggregate(s=Sum("total_hours"))["s"] or 0
    )
    if daily_used + total_mins > 24 * 60:
        return Response({"error": f"Daily limit exceeded ({minutes_to_hhmm(daily_used)} + {minutes_to_hhmm(total_mins)})"}, status=400)

    project_id = d.get("projectId") or d.get("project_id")
    ticket_id = d.get("ticketId") or d.get("ticket_id")
    task_id = d.get("taskId") or d.get("task_id")
    client_id = d.get("clientId") or d.get("client_id")
    ta_id = d.get("ticketAssignId") or d.get("ticket_assign_id")
    tms_id = d.get("ticketManagerAssignId") or d.get("ticket_manager_assign_id")

    proj = ProjectMaster.objects.filter(project_id=project_id).first() if is_valid_uuid(project_id) else None
    tkt = TicketMaster.objects.filter(ticket_id=ticket_id).first() if is_valid_uuid(ticket_id) else None
    tsk = TaskMaster.objects.filter(task_id=task_id).first() if is_valid_uuid(task_id) else None
    cli = ClientMaster.objects.filter(client_id=client_id).first() if is_valid_uuid(client_id) else (proj.client if proj else None)

    ta_obj = TicketAssignment.objects.filter(ticket_assignments_id=ta_id).first() if is_valid_uuid(ta_id) else None
    tms_obj = TicketManagerScope.objects.filter(id=tms_id).first() if is_valid_uuid(tms_id) else None
    if not ta_obj and not tms_obj and tkt:
        ta_obj = TicketAssignment.objects.filter(ticket=tkt, employee=emp, is_active=True).first()
        if not ta_obj:
            tms_obj = TicketManagerScope.objects.filter(ticket=tkt, manager=emp, is_active=True).first()

    if tms_obj:
        rem, _, _ = _assignment_remaining_minutes(tms_obj.id, "manager")
        billable_mins = min(total_mins, rem)
        non_billable_mins = total_mins - billable_mins
    elif ta_obj:
        rem, _, _ = _assignment_remaining_minutes(ta_obj.ticket_assignments_id, "employee")
        billable_mins = min(total_mins, rem)
        non_billable_mins = total_mins - billable_mins
    else:
        billable_mins = total_mins if not (tsk and tsk.internal_project) else 0
        non_billable_mins = total_mins - billable_mins

    draft_status = get_ts_status("Draft")
    entry = DailyTimesheetEntry.objects.create(
        employee=emp,
        client=cli,
        project=proj,
        ticket=tkt,
        task=tsk,
        ticket_assign=ta_obj,
        ticket_manager_assign=tms_obj,
        entry_date=entry_date,
        week_start_date=w_start,
        week_end_date=w_end,
        total_hours=total_mins,
        billable_hours=billable_mins,
        non_billable_hours=non_billable_mins,
        description=(d.get("description") or "").strip(),
        ticket_number=d.get("ticketNumber") or d.get("ticket_number"),
        status=draft_status,
    )
    return Response({"message": "Timesheet entry saved", "entry": serialize_entry(entry)}, status=201)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def ts_by_date_range(request):
    start = request.GET.get("startDate") or request.GET.get("fromDate")
    end = request.GET.get("endDate") or request.GET.get("toDate")
    emp_id = request.GET.get("employeeId") or request.user.id
    qs = DailyTimesheetEntry.objects.select_related(
        "employee", "manager", "client", "project", "ticket", "task", "status"
    ).filter(employee_id=emp_id)
    if start:
        qs = qs.filter(entry_date__gte=str(start).split("T")[0])
    if end:
        qs = qs.filter(entry_date__lte=str(end).split("T")[0])
    entries = [serialize_entry(e) for e in qs.order_by("entry_date", "created_at")]
    return Response({"entries": entries, "count": len(entries)})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def ts_week_status(request):
    w_start = request.GET.get("weekStart")
    w_end = request.GET.get("weekEnd")
    qs = DailyTimesheetEntry.objects.select_related("status").filter(employee_id=request.user.id)
    if w_start:
        qs = qs.filter(week_start_date=str(w_start).split("T")[0])
    if w_end:
        qs = qs.filter(week_end_date=str(w_end).split("T")[0])
    statuses = list(qs.values_list("status__name", flat=True).distinct())
    overall = statuses[0] if len(statuses) == 1 else ("Partially_Approved" if statuses else "Draft")
    return Response({"status": overall, "statuses": statuses, "entryCount": qs.count()})


@api_view(["PUT", "DELETE"])
@permission_classes([IsAuthenticated])
def ts_entry_detail(request, pk):
    entry = DailyTimesheetEntry.objects.select_related("status", "employee", "project", "ticket", "task", "client").filter(
        entry_id=pk, employee_id=request.user.id
    ).first()
    if not entry:
        return Response({"error": "Timesheet entry not found"}, status=404)

    editable = {"Draft", "Locked", "Saved", "Manager_Rejected", "Admin_Rejected"}
    if entry.status.name not in editable:
        return Response({"error": f"Cannot modify entry with status {entry.status.name}"}, status=400)

    if request.method == "DELETE":
        entry.delete()
        return Response({"message": "Entry deleted successfully"})

    d = request.data
    total_raw = d.get("totalHours") if "totalHours" in d else d.get("total_hours")
    if total_raw is not None:
        total_mins = hhmm_to_minutes(total_raw)
        if not total_mins or total_mins <= 0 or total_mins > 24 * 60:
            return Response({"error": "Invalid hours value (must be between 00:01 and 24:00)"}, status=400)
        used_other = int(
            DailyTimesheetEntry.objects.filter(employee_id=request.user.id, entry_date=entry.entry_date)
            .exclude(entry_id=entry.entry_id)
            .aggregate(s=Sum("total_hours"))["s"]
            or 0
        )
        if used_other + total_mins > 24 * 60:
            return Response({"error": f"Daily limit exceeded ({minutes_to_hhmm(used_other)} + {minutes_to_hhmm(total_mins)})"}, status=400)

        if entry.ticket_manager_assign_id:
            rem, _, _ = _assignment_remaining_minutes(entry.ticket_manager_assign_id, "manager", exclude_entry_id=entry.entry_id)
            bill = min(total_mins, rem)
            nbill = total_mins - bill
        elif entry.ticket_assign_id:
            rem, _, _ = _assignment_remaining_minutes(entry.ticket_assign_id, "employee", exclude_entry_id=entry.entry_id)
            bill = min(total_mins, rem)
            nbill = total_mins - bill
        else:
            bill = total_mins
            nbill = 0
        entry.total_hours = total_mins
        entry.billable_hours = bill
        entry.non_billable_hours = nbill

    if "description" in d:
        entry.description = (d.get("description") or "").strip()
    if "ticketNumber" in d or "ticket_number" in d:
        entry.ticket_number = d.get("ticketNumber") or d.get("ticket_number")
    if "taskId" in d or "task_id" in d:
        tid = d.get("taskId") or d.get("task_id")
        if is_valid_uuid(tid):
            entry.task = TaskMaster.objects.filter(task_id=tid).first()
    entry.save()
    return Response({"message": "Entry updated", "entry": serialize_entry(entry)})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def ts_submit_week(request):
    emp = request.user.employee
    w_start_str = request.data.get("weekStart") or request.data.get("weekStartDate")
    w_end_str = request.data.get("weekEnd") or request.data.get("weekEndDate")
    if not w_start_str or not w_end_str:
        return Response({"error": "Missing required fields (weekStart, weekEnd)"}, status=400)

    w_start = datetime.date.fromisoformat(str(w_start_str).split("T")[0])
    w_end = datetime.date.fromisoformat(str(w_end_str).split("T")[0])
    submitted_st = get_ts_status("Submitted")
    editable_names = ["Draft", "Locked", "Saved", "Manager_Rejected", "Admin_Rejected"]

    with transaction.atomic():
        entries_qs = DailyTimesheetEntry.objects.select_related(
            "ticket", "ticket_assign__assigned_by__role", "ticket_manager_assign__assigned_by__role", "status"
        ).filter(employee=emp, week_start_date=w_start, week_end_date=w_end)

        # Mon-Sat 8-24h validation (Admins exempt for flexibility)
        day_totals = defaultdict(int)
        for e in entries_qs:
            day_totals[e.entry_date] += int(e.total_hours or 0)

        if _role(request) != "ADMIN":
            for i in range(6):
                d_day = w_start + datetime.timedelta(days=i)
                mins = day_totals.get(d_day, 0)
                if mins < 8 * 60 or mins > 24 * 60:
                    msg = (
                        f"No time logged for {d_day.isoformat()}. Monday–Saturday entries are mandatory (8–24 hrs each)."
                        if mins == 0
                        else f"Invalid hours on {d_day.isoformat()}. Each weekday must have 8–24 hours."
                    )
                    return Response({"error": msg}, status=400)

        to_submit = list(entries_qs.filter(status__name__in=editable_names))
        role_name = (emp.role.name if emp.role else "EMPLOYEE").upper()
        module_mgr = emp.module_manager

        recalc_count = 0
        for e in to_submit:
            # Recalculate rejected entries
            if e.status.name in ("Manager_Rejected", "Admin_Rejected"):
                if e.ticket_manager_assign_id:
                    rem, _, _ = _assignment_remaining_minutes(e.ticket_manager_assign_id, "manager", exclude_entry_id=e.entry_id)
                    e.billable_hours = min(e.total_hours, rem)
                    e.non_billable_hours = max(0, e.total_hours - e.billable_hours)
                    recalc_count += 1
                elif e.ticket_assign_id:
                    rem, _, _ = _assignment_remaining_minutes(e.ticket_assign_id, "employee", exclude_entry_id=e.entry_id)
                    e.billable_hours = min(e.total_hours, rem)
                    e.non_billable_hours = max(0, e.total_hours - e.billable_hours)
                    recalc_count += 1

            # Determine approver
            mgr_to_assign = None
            t_code = e.ticket.zoho_crm_code if e.ticket else None
            if t_code == INTERNAL_TICKET_CODE:
                mgr_to_assign = module_mgr if (module_mgr and module_mgr.employee_id != emp.employee_id) else None
            elif role_name == "MANAGER":
                assigner = e.ticket_manager_assign.assigned_by if e.ticket_manager_assign else None
                if assigner and assigner.role and assigner.role.name.upper() == "MANAGER" and assigner.employee_id != emp.employee_id:
                    mgr_to_assign = assigner
                elif not assigner and e.project_id:
                    pma = ProjectManagerAssignment.objects.select_related("manager").filter(project_id=e.project_id, is_active=True).first()
                    if pma and pma.manager_id != emp.employee_id:
                        mgr_to_assign = pma.manager
            else:
                assigner = e.ticket_assign.assigned_by if e.ticket_assign else None
                if assigner and assigner.role and assigner.role.name.upper() == "MANAGER" and assigner.employee_id != emp.employee_id:
                    mgr_to_assign = assigner
                elif e.project_id:
                    pma = ProjectManagerAssignment.objects.select_related("manager").filter(project_id=e.project_id, is_active=True).first()
                    if pma and pma.manager_id != emp.employee_id:
                        mgr_to_assign = pma.manager

            if mgr_to_assign and mgr_to_assign.employee_id == emp.employee_id:
                mgr_to_assign = None

            e.manager = mgr_to_assign
            e.status = submitted_st
            e.submitted_at = timezone.now()
            e.rejected_at = None
            e.rejected_by = None
            e.rejection_reason = None
            e.save()

    return Response({
        "message": f"Submitted {len(to_submit)} entries.",
        "status": "Submitted",
        "count": len(to_submit),
        "recalculated": recalc_count,
    })


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def ts_history(request):
    qs = DailyTimesheetEntry.objects.select_related("status", "project", "ticket", "task", "manager").filter(
        employee_id=request.user.id
    )
    status_f = request.GET.get("status")
    if status_f and status_f != "All":
        qs = qs.filter(status__name__iexact=status_f)

    weeks = defaultdict(list)
    for e in qs.order_by("-week_start_date", "entry_date"):
        key = (iso_date(e.week_start_date), iso_date(e.week_end_date))
        weeks[key].append(serialize_entry(e))

    result = []
    for (ws, we), entries in weeks.items():
        tot = sum(x["total_hours"] for x in entries)
        bill = sum(x["billable_hours"] for x in entries)
        nbill = sum(x["non_billable_hours"] for x in entries)
        statuses = {x["status"] for x in entries}
        st = next(iter(statuses)) if len(statuses) == 1 else "Partially_Approved"
        result.append({
            "timesheet_id": f"{request.user.id}_{ws}",
            "week_start_date": ws,
            "week_end_date": we,
            "total_hours": tot,
            "total_hours_hhmm": minutes_to_hhmm(tot),
            "billable_hours": bill,
            "non_billable_hours": nbill,
            "status": st,
            "entry_count": len(entries),
            "entries": entries,
        })
    return Response({"history": result, "timesheets": result})


def _group_approvals(qs):
    grouped = defaultdict(list)
    for e in qs.select_related("employee__department", "project", "ticket", "task", "status", "manager").order_by(
        "-week_start_date", "entry_date"
    ):
        key = (str(e.employee_id), iso_date(e.week_start_date), iso_date(e.week_end_date))
        grouped[key].append(e)

    out = []
    for (emp_id, ws, we), rows in grouped.items():
        first = rows[0]
        emp = first.employee
        tot = sum(r.total_hours for r in rows)
        bill = sum(r.billable_hours for r in rows)
        nbill = sum(r.non_billable_hours for r in rows)
        out.append({
            "timesheet_id": f"{emp_id}_{ws}",
            "id": f"{emp_id}_{ws}",
            "employee_id": emp_id,
            "employee_code": emp.employee_code,
            "employee_name": emp.full_name,
            "designation": emp.designation,
            "department": emp.department.name if emp.department else None,
            "week_start_date": ws,
            "week_end_date": we,
            "total_hours": tot,
            "total_hours_hhmm": minutes_to_hhmm(tot),
            "billable_hours": bill,
            "non_billable_hours": nbill,
            "entry_count": len(rows),
            "status": first.status.name,
            "submitted_at": iso_dt(first.submitted_at),
            "entries": [serialize_entry(r) for r in rows],
        })
    return out


@api_view(["GET"])
@permission_classes([IsAdminOrManager])
def ts_pending_approvals(request):
    role = _role(request)
    if role == "ADMIN":
        qs = DailyTimesheetEntry.objects.filter(
            Q(status__name="Manager_Approved") | Q(status__name="Submitted", manager__isnull=True)
        )
    else:
        qs = DailyTimesheetEntry.objects.filter(manager_id=request.user.id, status__name="Submitted")
    approvals = _group_approvals(qs)
    return Response({"approvals": approvals, "timesheets": approvals, "count": len(approvals)})


@api_view(["GET"])
@permission_classes([IsAdmin])
def ts_admin_pending_approvals(request):
    qs = DailyTimesheetEntry.objects.filter(
        Q(status__name="Manager_Approved") | Q(status__name="Submitted")
    )
    approvals = _group_approvals(qs)
    return Response({"approvals": approvals, "timesheets": approvals, "count": len(approvals)})


@api_view(["POST"])
@permission_classes([IsAdminOrManager])
def ts_approve_reject_week(request):
    d = request.data
    emp_id = d.get("employeeId") or d.get("employee_id")
    ws = d.get("weekStartDate") or d.get("weekStart") or d.get("week_start_date")
    action = (d.get("action") or d.get("status") or "").lower()
    reason = d.get("rejectionReason") or d.get("reason") or d.get("comments") or ""
    role = _role(request)

    if not emp_id or not ws:
        return Response({"error": "employeeId and weekStartDate are required"}, status=400)
    if emp_id == request.user.id and role != "ADMIN":
        return Response({"error": "Self-approval is not allowed"}, status=403)

    is_approve = "approv" in action or action == "approve"
    if not is_approve and not reason.strip():
        return Response({"error": "Rejection reason is required"}, status=400)

    qs = DailyTimesheetEntry.objects.filter(employee_id=emp_id, week_start_date=str(ws).split("T")[0])
    if role == "MANAGER":
        qs = qs.filter(manager_id=request.user.id, status__name="Submitted")
    else:
        qs = qs.filter(status__name__in=["Submitted", "Manager_Approved"])

    if not qs.exists():
        return Response({"error": "No eligible timesheet entries found for this week"}, status=404)

    now = timezone.now()
    if is_approve:
        next_status_name = "Admin_Approved" if role == "ADMIN" else "Manager_Approved"
        next_st = get_ts_status(next_status_name)
        count = qs.update(status=next_st, approved_at=now, approved_by=request.user.employee, updated_at=now)
        Notification.objects.create(
            employee_id=emp_id,
            title="Timesheet Approved",
            message=f"Your timesheet for week {ws} has been {next_status_name.replace('_', ' ').lower()}.",
            type="SUCCESS",
        )
        return Response({"message": f"Approved {count} entries", "status": next_status_name, "count": count})
    else:
        next_status_name = "Admin_Rejected" if role == "ADMIN" else "Manager_Rejected"
        next_st = get_ts_status(next_status_name)
        count = qs.update(
            status=next_st,
            rejected_at=now,
            rejected_by=request.user.employee,
            rejection_reason=reason.strip(),
            updated_at=now,
        )
        Notification.objects.create(
            employee_id=emp_id,
            title="Timesheet Rejected",
            message=f"Your timesheet for week {ws} was rejected: {reason.strip()}",
            type="WARNING",
        )
        return Response({"message": f"Rejected {count} entries", "status": next_status_name, "count": count})


@api_view(["POST"])
@permission_classes([IsAdminOrManager])
def ts_recalculate_assignment(request):
    aid = request.data.get("assignmentId")
    atype = request.data.get("assignmentType")
    if not aid or atype not in ("employee", "manager"):
        return Response({"error": "assignmentId and assignmentType ('employee' or 'manager') are required"}, status=400)
    before = get_affected_entries_summary(aid, atype)
    if before["totalEntries"] == 0:
        return Response({"message": "No Draft or Submitted entries to recalculate", "entriesUpdated": 0, "assignmentId": aid, "assignmentType": atype})
    updated = recalculate_assignment_entries(aid, atype)
    after = get_affected_entries_summary(aid, atype)
    return Response({"message": "Entries recalculated successfully", "entriesUpdated": updated, "assignmentId": aid, "assignmentType": atype, "before": before, "after": after})


@api_view(["POST"])
@permission_classes([IsAdminOrManager])
def ts_recalculate_ticket(request, ticket_id):
    summary = recalculate_ticket_entries(ticket_id)
    return Response({"message": "All ticket entries recalculated successfully", **summary})


@api_view(["GET"])
@permission_classes([IsAdminOrManager])
def ts_affected_entries_preview(request):
    aid = request.GET.get("assignmentId")
    atype = request.GET.get("assignmentType")
    if not aid or not atype:
        return Response({"error": "assignmentId and assignmentType are required"}, status=400)
    summary = get_affected_entries_summary(aid, atype)
    return Response({"message": "Affected entries summary", "willBeRecalculated": summary["totalEntries"] > 0, **summary})
