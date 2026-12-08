import datetime
from django.db.models import Sum, Q
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from config.permissions import IsAdminOrManager, _role
from config.utils import iso_date, iso_dt
from accounts.models import Employee
from core.models import Notification
from projects.models import ProjectMaster, ProjectAssignment, ProjectManagerAssignment, TicketAssignment
from timesheets.models import DailyTimesheetEntry
from timesheets.views_entries import serialize_entry, get_ts_status, _group_approvals


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def employee_dashboard(request):
    today = timezone.localdate()
    w_start = today - datetime.timedelta(days=today.weekday())
    w_end = w_start + datetime.timedelta(days=6)
    m_start = today.replace(day=1)

    emp_id = request.user.id
    week_mins = int(
        DailyTimesheetEntry.objects.filter(
            employee_id=emp_id, entry_date__gte=w_start, entry_date__lte=w_end
        ).aggregate(s=Sum("total_hours"))["s"]
        or 0
    )
    pending = (
        DailyTimesheetEntry.objects.filter(employee_id=emp_id, status__name="Submitted")
        .values("week_start_date")
        .distinct()
        .count()
    )
    approved = (
        DailyTimesheetEntry.objects.filter(
            employee_id=emp_id, status__name__icontains="Approved", entry_date__gte=m_start
        )
        .values("week_start_date")
        .distinct()
        .count()
    )
    rejected = (
        DailyTimesheetEntry.objects.filter(
            employee_id=emp_id, status__name__icontains="Rejected", entry_date__gte=m_start
        )
        .values("week_start_date")
        .distinct()
        .count()
    )
    return Response({
        "weeklyHours": round(week_mins / 60.0, 2),
        "pendingTimesheets": pending,
        "approvedTimesheets": approved,
        "rejectedTimesheets": rejected,
    })


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def employee_weekly_progress(request):
    today = timezone.localdate()
    w_start = today - datetime.timedelta(days=today.weekday())
    days = []
    for i in range(7):
        d = w_start + datetime.timedelta(days=i)
        mins = int(
            DailyTimesheetEntry.objects.filter(employee_id=request.user.id, entry_date=d).aggregate(s=Sum("total_hours"))["s"] or 0
        )
        days.append({"date": d.isoformat(), "day": d.strftime("%a"), "hours": round(mins / 60.0, 2), "minutes": mins})
    return Response({"progress": days, "days": days})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def employee_recent_timesheets(request):
    limit = int(request.GET.get("limit", 10) or 10)
    qs = DailyTimesheetEntry.objects.select_related("project", "ticket", "task", "status").filter(
        employee_id=request.user.id
    ).order_by("-entry_date")[:limit]
    return Response({"timesheets": [serialize_entry(e) for e in qs]})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def employee_project_allocations(request):
    tas = TicketAssignment.objects.select_related("project", "ticket").filter(employee_id=request.user.id, is_active=True)
    return Response({
        "allocations": [
            {
                "project_id": str(t.project_id),
                "project_name": t.project.project_name,
                "ticket_id": str(t.ticket_id),
                "ticket_name": t.ticket.ticket_name,
                "allocated_minutes": t.billable_hours,
            }
            for t in tas
        ]
    })


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def employee_notifications(request):
    ns = Notification.objects.filter(employee_id=request.user.id)[:10]
    return Response({
        "notifications": [
            {"id": str(n.id), "title": n.title, "message": n.message, "is_read": n.is_read, "created_at": iso_dt(n.created_at)}
            for n in ns
        ]
    })


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def employee_monthly_summary(request):
    today = timezone.localdate()
    m_start = today.replace(day=1)
    qs = DailyTimesheetEntry.objects.filter(employee_id=request.user.id, entry_date__gte=m_start)
    tot = int(qs.aggregate(s=Sum("total_hours"))["s"] or 0)
    bill = int(qs.aggregate(s=Sum("billable_hours"))["s"] or 0)
    return Response({
        "totalHours": round(tot / 60.0, 2),
        "billableHours": round(bill / 60.0, 2),
        "nonBillableHours": round(max(0, tot - bill) / 60.0, 2),
        "daysLogged": qs.values("entry_date").distinct().count(),
    })


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def manager_dashboard(request):
    today = timezone.localdate()
    w_start = today - datetime.timedelta(days=today.weekday())
    w_end = w_start + datetime.timedelta(days=6)
    mgr_id = request.user.id

    team_count = Employee.objects.filter(
        Q(module_manager_id=mgr_id) | Q(reporting_manager_id=mgr_id), is_active=True
    ).count()
    pending = (
        DailyTimesheetEntry.objects.filter(manager_id=mgr_id, status__name="Submitted")
        .values("employee_id", "week_start_date")
        .distinct()
        .count()
    )
    week_mins = int(
        DailyTimesheetEntry.objects.filter(
            manager_id=mgr_id, entry_date__gte=w_start, entry_date__lte=w_end
        ).aggregate(s=Sum("total_hours"))["s"]
        or 0
    )
    return Response({
        "teamMembers": team_count,
        "pendingApprovals": pending,
        "weeklyHours": round(week_mins / 60.0, 2),
    })


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def admin_dashboard(request):
    today = timezone.localdate()
    m_start = today.replace(day=1)
    total_emp = Employee.objects.filter(is_active=True).count()
    total_proj = ProjectMaster.objects.filter(is_active=True).count()
    pending = (
        DailyTimesheetEntry.objects.filter(status__name__in=["Submitted", "Manager_Approved"])
        .values("employee_id", "week_start_date")
        .distinct()
        .count()
    )
    month_mins = int(
        DailyTimesheetEntry.objects.filter(entry_date__gte=m_start).aggregate(s=Sum("total_hours"))["s"] or 0
    )
    return Response({
        "totalEmployees": total_emp,
        "totalProjects": total_proj,
        "pendingApprovals": pending,
        "monthlyHours": round(month_mins / 60.0, 2),
    })


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def pending_timesheets(request):
    role = _role(request)
    status_param = request.GET.get("status")
    qs = DailyTimesheetEntry.objects.select_related(
        "employee__department", "manager", "project", "client", "ticket", "task", "status"
    ).all()

    if role == "MANAGER":
        target = status_param or "Submitted"
        qs = qs.filter(manager_id=request.user.id, status__name__iexact=target)
    elif role == "ADMIN":
        target = status_param or "Manager_Approved"
        qs = qs.filter(status__name__iexact=target)
    else:
        qs = qs.filter(employee_id=request.user.id)

    entries = [serialize_entry(e) for e in qs.order_by("-week_start_date", "-entry_date")]
    return Response({"timesheets": entries, "count": len(entries)})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def timesheet_week_entries(request, timesheet_id):
    if "_" not in timesheet_id:
        return Response({"error": "Invalid timesheetId"}, status=400)
    emp_id, ws = timesheet_id.split("_", 1)
    qs = DailyTimesheetEntry.objects.select_related(
        "employee", "manager", "client", "project", "ticket", "task", "status"
    ).filter(employee_id=emp_id, week_start_date=ws)
    return Response({"entries": [serialize_entry(e) for e in qs.order_by("entry_date")]})


@api_view(["PUT", "POST"])
@permission_classes([IsAdminOrManager])
def dashboard_approve_timesheet(request, timesheet_id):
    if "_" not in timesheet_id:
        return Response({"error": "Invalid timesheetId"}, status=400)
    emp_id, ws = timesheet_id.split("_", 1)
    role = _role(request)
    now = timezone.now()
    next_name = "Admin_Approved" if role == "ADMIN" else "Manager_Approved"
    next_st = get_ts_status(next_name)
    qs = DailyTimesheetEntry.objects.filter(employee_id=emp_id, week_start_date=ws)
    if role == "MANAGER":
        qs = qs.filter(manager_id=request.user.id, status__name="Submitted")
    else:
        qs = qs.filter(status__name__in=["Submitted", "Manager_Approved"])
    if not qs.exists():
        return Response({"error": "Timesheet not found or already processed"}, status=404)
    qs.update(status=next_st, approved_at=now, approved_by=request.user.employee, updated_at=now)
    return Response({"message": "Timesheet approved successfully", "status": next_name})


@api_view(["PUT", "POST"])
@permission_classes([IsAdminOrManager])
def dashboard_reject_timesheet(request, timesheet_id):
    comment = request.data.get("comment") or request.data.get("reason") or request.data.get("rejectionReason") or ""
    if not comment.strip():
        return Response({"error": "Rejection reason is required"}, status=400)
    if "_" not in timesheet_id:
        return Response({"error": "Invalid timesheetId"}, status=400)
    emp_id, ws = timesheet_id.split("_", 1)
    role = _role(request)
    now = timezone.now()
    next_name = "Admin_Rejected" if role == "ADMIN" else "Manager_Rejected"
    next_st = get_ts_status(next_name)
    qs = DailyTimesheetEntry.objects.filter(employee_id=emp_id, week_start_date=ws)
    if role == "MANAGER":
        qs = qs.filter(manager_id=request.user.id, status__name="Submitted")
    else:
        qs = qs.filter(status__name__in=["Submitted", "Manager_Approved"])
    if not qs.exists():
        return Response({"error": "Timesheet not found or already processed"}, status=404)
    qs.update(
        status=next_st,
        rejected_at=now,
        rejected_by=request.user.employee,
        rejection_reason=comment.strip(),
        updated_at=now,
    )
    return Response({"message": "Timesheet rejected successfully", "status": next_name})


@api_view(["POST"])
@permission_classes([IsAdminOrManager])
def dashboard_bulk_approve(request):
    return _dashboard_bulk_exec(request, "approve")


@api_view(["POST"])
@permission_classes([IsAdminOrManager])
def dashboard_bulk_reject(request):
    return _dashboard_bulk_exec(request, "reject")


def _dashboard_bulk_exec(request, mode):
    ids = request.data.get("timesheetIds") or request.data.get("ids") or []
    comment = request.data.get("comment") or request.data.get("reason") or "Bulk processed"
    role = _role(request)
    now = timezone.now()
    processed = 0
    for tid in ids:
        if "_" not in str(tid):
            continue
        emp_id, ws = str(tid).split("_", 1)
        qs = DailyTimesheetEntry.objects.filter(employee_id=emp_id, week_start_date=ws)
        if mode == "approve":
            st = get_ts_status("Admin_Approved" if role == "ADMIN" else "Manager_Approved")
            processed += qs.update(status=st, approved_at=now, approved_by=request.user.employee, updated_at=now)
        else:
            st = get_ts_status("Admin_Rejected" if role == "ADMIN" else "Manager_Rejected")
            processed += qs.update(status=st, rejected_at=now, rejected_by=request.user.employee, rejection_reason=comment, updated_at=now)
    return Response({"message": f"Bulk {mode} completed", "processed": processed})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def dashboard_timesheet_history(request):
    qs = DailyTimesheetEntry.objects.filter(manager_id=request.user.id) if _role(request) == "MANAGER" else DailyTimesheetEntry.objects.filter(employee_id=request.user.id)
    groups = _group_approvals(qs)
    return Response({"history": groups, "timesheets": groups})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def manager_team_count(request):
    cnt = Employee.objects.filter(
        Q(module_manager_id=request.user.id) | Q(reporting_manager_id=request.user.id), is_active=True
    ).count()
    return Response({"count": cnt, "teamCount": cnt})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def manager_pending_count(request):
    cnt = (
        DailyTimesheetEntry.objects.filter(manager_id=request.user.id, status__name="Submitted")
        .values("employee_id", "week_start_date")
        .distinct()
        .count()
    )
    return Response({"count": cnt, "pendingApprovals": cnt})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def manager_approved_week_count(request):
    today = timezone.localdate()
    w_start = today - datetime.timedelta(days=today.weekday())
    cnt = (
        DailyTimesheetEntry.objects.filter(
            manager_id=request.user.id,
            status__name__icontains="Approved",
            week_start_date__gte=w_start,
        )
        .values("employee_id", "week_start_date")
        .distinct()
        .count()
    )
    return Response({"count": cnt, "approvedThisWeek": cnt})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def manager_team_hours_week(request):
    today = timezone.localdate()
    w_start = today - datetime.timedelta(days=today.weekday())
    w_end = w_start + datetime.timedelta(days=6)
    mins = int(
        DailyTimesheetEntry.objects.filter(
            manager_id=request.user.id, entry_date__gte=w_start, entry_date__lte=w_end
        ).aggregate(s=Sum("total_hours"))["s"]
        or 0
    )
    return Response({"totalHours": mins, "hours": round(mins / 60.0, 2)})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def manager_team_submission_progress(request):
    today = timezone.localdate()
    m_start = today.replace(day=1)
    emps = Employee.objects.filter(
        Q(module_manager_id=request.user.id) | Q(reporting_manager_id=request.user.id), is_active=True
    )
    progress = []
    for e in emps:
        sub = (
            DailyTimesheetEntry.objects.filter(
                employee=e,
                week_start_date__gte=m_start,
                status__name__in=["Submitted", "Manager_Approved", "Admin_Approved"],
            )
            .values("week_start_date")
            .distinct()
            .count()
        )
        progress.append({
            "id": str(e.employee_id),
            "name": e.full_name,
            "submitted": sub,
            "total": 4,
            "percentage": min(100, round((sub / 4.0) * 100)),
        })
    return Response({"progress": progress})
