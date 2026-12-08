import datetime
from decimal import Decimal
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from config.permissions import IsAdminOrHR, IsAdminHROrManager, _role
from config.utils import iso_date, iso_dt, js_round, is_valid_uuid
from accounts.models import Employee
from projects.models import ProjectMaster
from workforce.models import (
    LeaveType,
    LeaveBalance,
    LeaveRequest,
    TravelRequest,
    ExpenseClaim,
    OfficeGeofence,
    AttendanceLog,
    AttendanceBreak,
    AttendanceRegularization,
    CompanyHoliday,
    CompanyAnnouncement,
    CompanyDocument,
)
from workforce.geofence_service import evaluate_location


# ============================================================
# LEAVES
# ============================================================
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def leave_types_list(request):
    rows = [
        {
            "id": lt.id,
            "code": lt.code,
            "name": lt.name,
            "description": lt.description,
            "default_days_per_year": float(lt.default_days_per_year),
            "is_paid": lt.is_paid,
        }
        for lt in LeaveType.objects.filter(is_active=True).order_by("id")
    ]
    return Response(rows)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_leave_balances(request):
    year = int(request.GET.get("year") or timezone.localdate().year)
    emp = request.user.employee
    qs = LeaveBalance.objects.select_related("leave_type").filter(employee=emp, year=year)
    if not qs.exists():
        for lt in LeaveType.objects.filter(is_active=True):
            LeaveBalance.objects.get_or_create(
                employee=emp,
                leave_type=lt,
                year=year,
                defaults={
                    "allocated_days": lt.default_days_per_year,
                    "used_days": 0,
                    "pending_days": 0,
                    "remaining_days": lt.default_days_per_year,
                },
            )
        qs = LeaveBalance.objects.select_related("leave_type").filter(employee=emp, year=year)

    rows = [
        {
            "id": b.id,
            "leave_type_id": b.leave_type_id,
            "code": b.leave_type.code,
            "name": b.leave_type.name,
            "leave_type_name": b.leave_type.name,
            "year": b.year,
            "allocated_days": float(b.allocated_days),
            "used_days": float(b.used_days),
            "pending_days": float(b.pending_days),
            "remaining_days": float(b.remaining_days),
        }
        for b in qs.order_by("leave_type__id")
    ]
    return Response(rows)


def _serialize_leave_req(lr: LeaveRequest):
    return {
        "id": str(lr.id),
        "employee_id": str(lr.employee_id),
        "employee_code": lr.employee.employee_code,
        "employee_name": lr.employee.full_name,
        "first_name": lr.employee.first_name,
        "last_name": lr.employee.last_name,
        "department": lr.employee.department.name if lr.employee.department else None,
        "leave_type_id": lr.leave_type_id,
        "leave_type_code": lr.leave_type.code,
        "leave_type_name": lr.leave_type.name,
        "start_date": iso_date(lr.start_date),
        "end_date": iso_date(lr.end_date),
        "total_days": float(lr.total_days),
        "reason": lr.reason,
        "status": lr.status,
        "approved_by": str(lr.approved_by_id) if lr.approved_by_id else None,
        "approved_by_name": lr.approved_by.full_name if lr.approved_by else None,
        "approval_comments": lr.approval_comments,
        "created_at": iso_dt(lr.created_at),
    }


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_leave_requests(request):
    qs = LeaveRequest.objects.select_related("employee__department", "leave_type", "approved_by").filter(
        employee_id=request.user.id
    )
    return Response([_serialize_leave_req(r) for r in qs])


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def apply_leave(request):
    d = request.data
    lt_id = d.get("leaveTypeId") or d.get("leave_type_id")
    start = d.get("startDate") or d.get("start_date")
    end = d.get("endDate") or d.get("end_date")
    days = Decimal(str(d.get("totalDays") or d.get("total_days") or 1))
    reason = d.get("reason") or ""

    lt = LeaveType.objects.filter(id=lt_id).first()
    if not lt or not start or not end:
        return Response({"error": "leaveTypeId, startDate, and endDate are required"}, status=400)

    emp = request.user.employee
    year = datetime.date.fromisoformat(str(start).split("T")[0]).year
    with transaction.atomic():
        bal, _ = LeaveBalance.objects.get_or_create(
            employee=emp,
            leave_type=lt,
            year=year,
            defaults={
                "allocated_days": lt.default_days_per_year,
                "used_days": 0,
                "pending_days": 0,
                "remaining_days": lt.default_days_per_year,
            },
        )
        if bal.remaining_days < days and lt.code != "CO":
            return Response({"error": f"Insufficient leave balance (Remaining: {bal.remaining_days})"}, status=400)

        bal.pending_days = bal.pending_days + days
        bal.remaining_days = max(Decimal("0"), bal.remaining_days - days)
        bal.save(update_fields=["pending_days", "remaining_days"])

        lr = LeaveRequest.objects.create(
            employee=emp,
            leave_type=lt,
            start_date=start,
            end_date=end,
            total_days=days,
            reason=reason,
            status="Pending",
        )
    return Response({"message": "Leave application submitted", "request": _serialize_leave_req(lr)}, status=201)


@api_view(["GET"])
@permission_classes([IsAdminHROrManager])
def leave_pending_approvals(request):
    qs = LeaveRequest.objects.select_related("employee__department", "leave_type", "approved_by").filter(status="Pending")
    if _role(request) == "MANAGER":
        qs = qs.filter(Q(employee__module_manager_id=request.user.id) | Q(employee__reporting_manager_id=request.user.id))
    return Response([_serialize_leave_req(r) for r in qs])


@api_view(["POST"])
@permission_classes([IsAdminHROrManager])
def approve_leave(request, pk):
    return _review_leave_exec(request, pk, "approve")


@api_view(["POST"])
@permission_classes([IsAdminHROrManager])
def reject_leave(request, pk):
    return _review_leave_exec(request, pk, "reject")


def _review_leave_exec(request, pk, decision):
    lr = LeaveRequest.objects.select_related("employee", "leave_type").filter(id=pk).first()
    if not lr:
        return Response({"error": "Leave request not found"}, status=404)
    if lr.status != "Pending":
        return Response({"error": "Leave request already processed"}, status=400)

    comments = request.data.get("comments") or ""
    year = lr.start_date.year
    with transaction.atomic():
        bal = LeaveBalance.objects.filter(employee=lr.employee, leave_type=lr.leave_type, year=year).first()
        if decision == "approve":
            lr.status = "Approved"
            if bal:
                bal.pending_days = max(Decimal("0"), bal.pending_days - lr.total_days)
                bal.used_days = bal.used_days + lr.total_days
                bal.save(update_fields=["pending_days", "used_days"])
        else:
            lr.status = "Rejected"
            if bal:
                bal.pending_days = max(Decimal("0"), bal.pending_days - lr.total_days)
                bal.remaining_days = bal.remaining_days + lr.total_days
                bal.save(update_fields=["pending_days", "remaining_days"])
        lr.approved_by = request.user.employee
        lr.approval_comments = comments
        lr.save()
    return Response({"message": f"Leave {lr.status.lower()}", "request": _serialize_leave_req(lr)})


# ============================================================
# TRAVEL
# ============================================================
def _serialize_travel(tr: TravelRequest):
    return {
        "id": str(tr.id),
        "employee_id": str(tr.employee_id),
        "employee_code": tr.employee.employee_code,
        "employee_name": tr.employee.full_name,
        "destination": tr.destination,
        "purpose": tr.purpose,
        "travel_mode": tr.travel_mode,
        "departure_date": iso_date(tr.departure_date),
        "return_date": iso_date(tr.return_date),
        "estimated_cost": float(tr.estimated_cost),
        "estimated_budget": float(tr.estimated_cost),
        "advance_required": float(tr.advance_required),
        "status": tr.status,
        "comments": tr.comments,
        "approved_by_name": tr.approved_by.full_name if tr.approved_by else None,
        "created_at": iso_dt(tr.created_at),
    }


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_travel_requests(request):
    qs = TravelRequest.objects.select_related("employee", "approved_by").filter(employee_id=request.user.id)
    return Response([_serialize_travel(t) for t in qs])


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def create_travel_request(request):
    d = request.data
    dest = d.get("destination")
    dep = d.get("departureDate") or d.get("departure_date")
    ret = d.get("returnDate") or d.get("return_date")
    if not dest or not dep or not ret:
        return Response({"error": "destination, departureDate, and returnDate are required"}, status=400)
    tr = TravelRequest.objects.create(
        employee=request.user.employee,
        destination=dest,
        purpose=d.get("purpose") or "",
        travel_mode=d.get("travelMode") or d.get("travel_mode") or "Flight",
        departure_date=dep,
        return_date=ret,
        estimated_cost=Decimal(str(d.get("estimatedCost") or d.get("estimatedBudget") or d.get("estimated_cost") or 0)),
        advance_required=Decimal(str(d.get("advanceRequired") or 0)),
        status="Pending",
    )
    return Response({"message": "Travel request submitted", "request": _serialize_travel(tr)}, status=201)


@api_view(["GET"])
@permission_classes([IsAdminHROrManager])
def travel_pending_approvals(request):
    qs = TravelRequest.objects.select_related("employee", "approved_by").filter(status="Pending")
    return Response([_serialize_travel(t) for t in qs])


@api_view(["POST"])
@permission_classes([IsAdminHROrManager])
def approve_travel(request, pk):
    return _review_travel_exec(request, pk, "approve")


@api_view(["POST"])
@permission_classes([IsAdminHROrManager])
def reject_travel(request, pk):
    return _review_travel_exec(request, pk, "reject")


def _review_travel_exec(request, pk, decision):
    tr = TravelRequest.objects.select_related("employee").filter(id=pk).first()
    if not tr:
        return Response({"error": "Travel request not found"}, status=404)
    tr.status = "Approved" if decision == "approve" else "Rejected"
    tr.approved_by = request.user.employee
    tr.comments = request.data.get("comments") or ""
    tr.save()
    return Response({"message": f"Travel request {tr.status.lower()}", "request": _serialize_travel(tr)})


# ============================================================
# EXPENSES
# ============================================================
def _serialize_expense(ec: ExpenseClaim):
    return {
        "id": str(ec.id),
        "employee_id": str(ec.employee_id),
        "employee_code": ec.employee.employee_code,
        "employee_name": ec.employee.full_name,
        "category": ec.category,
        "amount": float(ec.amount),
        "currency": ec.currency,
        "expense_date": iso_date(ec.expense_date),
        "description": ec.description,
        "receipt_url": ec.receipt_url,
        "project_id": str(ec.project_id) if ec.project_id else None,
        "project_name": ec.project.project_name if ec.project else None,
        "status": ec.status,
        "comments": ec.comments,
        "reimbursement_status": ec.reimbursement_status,
        "reimbursed_at": iso_dt(ec.reimbursed_at),
        "created_at": iso_dt(ec.created_at),
    }


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_expense_claims(request):
    qs = ExpenseClaim.objects.select_related("employee", "project", "approved_by").filter(employee_id=request.user.id)
    return Response([_serialize_expense(e) for e in qs])


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def create_expense_claim(request):
    d = request.data
    cat = d.get("category")
    amt = d.get("amount")
    exp_date = d.get("expenseDate") or d.get("expense_date")
    if not cat or not amt or not exp_date:
        return Response({"error": "category, amount, and expenseDate are required"}, status=400)
    proj_id = d.get("projectId") or d.get("project_id")
    proj = ProjectMaster.objects.filter(project_id=proj_id).first() if is_valid_uuid(proj_id) else None
    ec = ExpenseClaim.objects.create(
        employee=request.user.employee,
        category=cat,
        amount=Decimal(str(amt)),
        currency=d.get("currency") or "INR",
        expense_date=exp_date,
        description=d.get("description") or "",
        receipt_url=d.get("receiptUrl") or d.get("receipt_url"),
        project=proj,
        status="Pending",
        reimbursement_status="Pending",
    )
    return Response({"message": "Expense claim submitted", "claim": _serialize_expense(ec)}, status=201)


@api_view(["GET"])
@permission_classes([IsAdminHROrManager])
def expense_pending_approvals(request):
    qs = ExpenseClaim.objects.select_related("employee", "project", "approved_by").filter(
        Q(status="Pending") | Q(status="Approved", reimbursement_status="Pending")
    )
    return Response([_serialize_expense(e) for e in qs])


@api_view(["POST"])
@permission_classes([IsAdminHROrManager])
def approve_expense(request, pk):
    return _review_expense_exec(request, pk, "approve")


@api_view(["POST"])
@permission_classes([IsAdminHROrManager])
def reject_expense(request, pk):
    return _review_expense_exec(request, pk, "reject")


def _review_expense_exec(request, pk, decision):
    ec = ExpenseClaim.objects.select_related("employee").filter(id=pk).first()
    if not ec:
        return Response({"error": "Expense claim not found"}, status=404)
    ec.status = "Approved" if decision == "approve" else "Rejected"
    ec.approved_by = request.user.employee
    ec.comments = request.data.get("comments") or ""
    ec.save()
    return Response({"message": f"Expense {ec.status.lower()}", "claim": _serialize_expense(ec)})


@api_view(["PATCH", "POST"])
@permission_classes([IsAdminOrHR])
def reimburse_expense(request, pk):
    ec = ExpenseClaim.objects.filter(id=pk).first()
    if not ec:
        return Response({"error": "Expense claim not found"}, status=404)
    ec.reimbursement_status = request.data.get("reimbursementStatus") or "Paid"
    ec.reimbursed_at = timezone.now()
    ec.save()
    return Response({"message": "Expense reimbursed", "claim": _serialize_expense(ec)})


# ============================================================
# ATTENDANCE & GEOFENCE
# ============================================================
def _serialize_att_log(log: AttendanceLog):
    return {
        "id": str(log.id),
        "employee_id": str(log.employee_id),
        "employee_code": log.employee.employee_code if log.employee else None,
        "first_name": log.employee.first_name if log.employee else None,
        "last_name": log.employee.last_name if log.employee else None,
        "email": log.employee.email if log.employee else None,
        "department_name": log.employee.department.name if (log.employee and log.employee.department) else None,
        "designation_name": log.employee.designation if log.employee else None,
        "punch_date": iso_date(log.punch_date),
        "check_in_time": iso_dt(log.check_in_time),
        "check_out_time": iso_dt(log.check_out_time),
        "check_in_address": log.check_in_address,
        "check_out_address": log.check_out_address,
        "is_geofence_compliant": log.is_geofence_compliant,
        "work_mode": log.work_mode,
        "status": log.status,
        "total_work_minutes": log.total_work_minutes,
        "total_break_minutes": log.total_break_minutes,
        "notes": log.notes,
    }


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def attendance_today(request):
    today = timezone.localdate()
    log = AttendanceLog.objects.filter(employee_id=request.user.id, punch_date=today).first()
    if not log:
        return Response({
            "success": True,
            "data": {
                "hasCheckedIn": False,
                "hasCheckedOut": False,
                "isOnBreak": False,
                "checkInTime": None,
                "checkOutTime": None,
                "totalWorkMinutes": 0,
                "totalBreakMinutes": 0,
                "workMode": "OFFICE",
                "isGeofenceCompliant": True,
            },
        })
    active_break = AttendanceBreak.objects.filter(attendance=log, break_end__isnull=True).first()
    return Response({
        "success": True,
        "data": {
            "hasCheckedIn": True,
            "hasCheckedOut": bool(log.check_out_time),
            "isOnBreak": bool(active_break),
            "currentBreak": {"id": str(active_break.id), "break_type": active_break.break_type, "break_start": iso_dt(active_break.break_start)} if active_break else None,
            "checkInTime": iso_dt(log.check_in_time),
            "checkOutTime": iso_dt(log.check_out_time),
            "totalWorkMinutes": log.total_work_minutes,
            "totalBreakMinutes": log.total_break_minutes,
            "workMode": log.work_mode,
            "isGeofenceCompliant": log.is_geofence_compliant,
            "checkInAddress": log.check_in_address,
            "checkOutAddress": log.check_out_address,
            "status": log.status,
            "logId": str(log.id),
        },
    })


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def attendance_check_in(request):
    today = timezone.localdate()
    if AttendanceLog.objects.filter(employee_id=request.user.id, punch_date=today).exists():
        return Response({"success": False, "error": "You have already checked in for today."}, status=400)

    d = request.data
    lat = d.get("latitude")
    lon = d.get("longitude")
    is_compliant = True
    work_mode = d.get("workMode") or "OFFICE"
    if lat and lon:
        geo = evaluate_location(lat, lon)
        is_compliant = geo["isCompliant"]
        work_mode = geo["workMode"]

    now = timezone.localtime()
    is_late = now.hour > 9 or (now.hour == 9 and now.minute > 45)
    att_status = "LATE" if is_late else "PRESENT"
    default_addr = "Shende Industries Baner Corporate Office" if is_compliant else "Remote / External Location"
    log = AttendanceLog.objects.create(
        employee=request.user.employee,
        punch_date=today,
        check_in_time=now,
        check_in_latitude=Decimal(str(lat)) if lat else None,
        check_in_longitude=Decimal(str(lon)) if lon else None,
        check_in_address=d.get("address") or default_addr,
        is_geofence_compliant=is_compliant,
        work_mode=work_mode,
        status=att_status,
        ip_address=request.META.get("REMOTE_ADDR"),
        notes=d.get("notes"),
    )
    return Response({
        "success": True,
        "data": _serialize_att_log(log),
        "message": f"Successfully checked in at {now.strftime('%H:%M')} ({work_mode})",
    }, status=201)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def attendance_check_out(request):
    today = timezone.localdate()
    log = AttendanceLog.objects.filter(employee_id=request.user.id, punch_date=today).first()
    if not log:
        return Response({"success": False, "error": "No active check-in record found for today."}, status=400)
    if log.check_out_time:
        return Response({"success": False, "error": "You have already checked out for today."}, status=400)

    now = timezone.now()
    active_break = AttendanceBreak.objects.filter(attendance=log, break_end__isnull=True).first()
    added_break = 0
    if active_break:
        added_break = max(1, js_round((now - active_break.break_start).total_seconds() / 60.0))
        active_break.break_end = now
        active_break.duration_minutes = added_break
        active_break.save()

    elapsed_mins = max(0, js_round((now - log.check_in_time).total_seconds() / 60.0)) if log.check_in_time else 0
    tot_break = int(log.total_break_minutes or 0) + added_break
    tot_work = max(0, elapsed_mins - tot_break)

    d = request.data
    log.check_out_time = now
    if d.get("latitude"):
        log.check_out_latitude = Decimal(str(d["latitude"]))
    if d.get("longitude"):
        log.check_out_longitude = Decimal(str(d["longitude"]))
    log.check_out_address = d.get("address") or "Shende Industries Baner Corporate Office"
    log.total_break_minutes = tot_break
    log.total_work_minutes = tot_work
    if d.get("notes"):
        log.notes = (f"{log.notes} | " if log.notes else "") + f"Checkout note: {d['notes']}"
    log.save()
    return Response({
        "success": True,
        "data": _serialize_att_log(log),
        "message": f"Successfully checked out. Total logged work: {tot_work / 60.0:.1f} hours.",
    })


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def attendance_break_start(request):
    today = timezone.localdate()
    log = AttendanceLog.objects.filter(employee_id=request.user.id, punch_date=today).first()
    if not log or log.check_out_time:
        return Response({"success": False, "error": "You must be actively checked in to take a break."}, status=400)
    if AttendanceBreak.objects.filter(attendance=log, break_end__isnull=True).exists():
        return Response({"success": False, "error": "You are already on an active break."}, status=400)
    btype = request.data.get("breakType") or "TEA"
    brk = AttendanceBreak.objects.create(attendance=log, break_type=btype)
    return Response({
        "success": True,
        "data": {"id": str(brk.id), "break_type": brk.break_type, "break_start": iso_dt(brk.break_start)},
        "message": f"{btype} break started.",
    }, status=201)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def attendance_break_end(request):
    today = timezone.localdate()
    log = AttendanceLog.objects.filter(employee_id=request.user.id, punch_date=today).first()
    if not log:
        return Response({"success": False, "error": "Attendance record not found."}, status=400)
    brk = AttendanceBreak.objects.filter(attendance=log, break_end__isnull=True).first()
    if not brk:
        return Response({"success": False, "error": "No active break found to resume from."}, status=400)
    now = timezone.now()
    dur = max(1, js_round((now - brk.break_start).total_seconds() / 60.0))
    brk.break_end = now
    brk.duration_minutes = dur
    brk.save()
    log.total_break_minutes = int(log.total_break_minutes or 0) + dur
    log.save(update_fields=["total_break_minutes", "updated_at"])
    return Response({
        "success": True,
        "data": {"breakDurationMinutes": dur, "totalBreakMinutes": log.total_break_minutes},
        "message": f"{brk.break_type} break ended ({dur} mins). Welcome back!",
    })


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def attendance_my_history(request):
    today = timezone.localdate()
    month = int(request.GET.get("month") or today.month)
    year = int(request.GET.get("year") or today.year)
    logs = list(
        AttendanceLog.objects.select_related("employee__department").filter(
            employee_id=request.user.id, punch_date__month=month, punch_date__year=year
        )
    )
    total_days = len(logs)
    present_cnt = sum(1 for l in logs if l.status in ("PRESENT", "LATE"))
    office_cnt = sum(1 for l in logs if l.work_mode == "OFFICE")
    remote_cnt = sum(1 for l in logs if l.work_mode == "REMOTE")
    late_cnt = sum(1 for l in logs if l.status == "LATE")
    tot_mins = sum(int(l.total_work_minutes or 0) for l in logs)
    avg_mins = js_round(tot_mins / total_days) if total_days > 0 else 0
    return Response({
        "success": True,
        "data": {
            "month": month,
            "year": year,
            "stats": {
                "totalDays": total_days,
                "presentCount": present_cnt,
                "officeCount": office_cnt,
                "remoteCount": remote_cnt,
                "lateCount": late_cnt,
                "avgHoursPerDay": f"{avg_mins / 60.0:.1f}",
            },
            "logs": [_serialize_att_log(l) for l in logs],
        },
    })


@api_view(["GET"])
@permission_classes([IsAdminHROrManager])
def attendance_master_register(request):
    target_date = request.GET.get("date") or timezone.localdate().isoformat()
    dept = request.GET.get("department")
    work_mode = request.GET.get("workMode")

    emps = Employee.objects.select_related("department").filter(is_active=True).order_by("employee_code")
    if dept and dept != "All":
        emps = emps.filter(department__name__iexact=dept)

    logs_map = {
        str(l.employee_id): l
        for l in AttendanceLog.objects.filter(punch_date=target_date)
    }

    records = []
    for e in emps:
        log = logs_map.get(str(e.employee_id))
        if work_mode and (not log or log.work_mode != work_mode):
            continue
        records.append({
            "id": str(log.id) if log else None,
            "employee_id": str(e.employee_id),
            "employee_code": e.employee_code,
            "first_name": e.first_name,
            "last_name": e.last_name,
            "email": e.email,
            "department_name": e.department.name if e.department else None,
            "designation_name": e.designation,
            "punch_date": target_date,
            "check_in_time": iso_dt(log.check_in_time) if log else None,
            "check_out_time": iso_dt(log.check_out_time) if log else None,
            "check_in_address": log.check_in_address if log else None,
            "is_geofence_compliant": log.is_geofence_compliant if log else True,
            "work_mode": log.work_mode if log else None,
            "status": log.status if log else "ABSENT",
            "total_work_minutes": log.total_work_minutes if log else 0,
        })

    present_cnt = sum(1 for r in records if r["status"] in ("PRESENT", "LATE"))
    return Response({
        "success": True,
        "data": {
            "date": target_date,
            "stats": {
                "totalEmployees": len(records),
                "presentCount": present_cnt,
                "notPunchedCount": len(records) - present_cnt,
                "lateCount": sum(1 for r in records if r["status"] == "LATE"),
                "officeCount": sum(1 for r in records if r["work_mode"] == "OFFICE"),
                "remoteCount": sum(1 for r in records if r["work_mode"] == "REMOTE"),
            },
            "records": records,
        },
    })


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def create_regularization(request):
    d = request.data
    target_date = d.get("punchDate") or d.get("attendanceDate")
    req_in = d.get("requestedCheckIn")
    req_out = d.get("requestedCheckOut")
    reason = d.get("reason")
    if not target_date or not req_in or not req_out or not reason:
        return Response({"success": False, "error": "All regularization fields are required."}, status=400)

    def _ts(dt_str, t_str):
        if "T" in str(t_str):
            return t_str
        parts = f"{t_str}:00" if len(str(t_str)) == 5 else str(t_str)
        return f"{dt_str}T{parts}"

    reg = AttendanceRegularization.objects.create(
        employee=request.user.employee,
        punch_date=target_date,
        requested_check_in=_ts(target_date, req_in),
        requested_check_out=_ts(target_date, req_out),
        reason=reason,
        status="PENDING",
    )
    return Response({
        "success": True,
        "data": {"id": str(reg.id), "punch_date": iso_date(reg.punch_date), "status": reg.status},
        "message": "Attendance regularization request submitted for manager review.",
    }, status=201)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def list_regularizations(request):
    qs = AttendanceRegularization.objects.select_related("employee__department").all()
    if _role(request) == "EMPLOYEE":
        qs = qs.filter(employee_id=request.user.id)
    rows = [
        {
            "id": str(r.id),
            "employee_id": str(r.employee_id),
            "employee_code": r.employee.employee_code,
            "first_name": r.employee.first_name,
            "last_name": r.employee.last_name,
            "department_name": r.employee.department.name if r.employee.department else None,
            "punch_date": iso_date(r.punch_date),
            "requested_check_in": iso_dt(r.requested_check_in),
            "requested_check_out": iso_dt(r.requested_check_out),
            "reason": r.reason,
            "status": r.status,
            "reviewer_comments": r.reviewer_comments,
            "created_at": iso_dt(r.created_at),
        }
        for r in qs
    ]
    return Response({"success": True, "data": rows})


@api_view(["PUT", "POST"])
@permission_classes([IsAdminHROrManager])
def review_regularization(request, pk):
    reg = AttendanceRegularization.objects.select_related("employee").filter(id=pk).first()
    if not reg:
        return Response({"success": False, "error": "Regularization request not found"}, status=404)
    st = (request.data.get("status") or "").upper()
    if st not in ("APPROVED", "REJECTED"):
        return Response({"success": False, "error": "Status must be APPROVED or REJECTED"}, status=400)

    comments = request.data.get("reviewerComments") or request.data.get("reviewNotes") or ""
    reg.status = st
    reg.reviewed_by = request.user.employee
    reg.reviewed_at = timezone.now()
    reg.reviewer_comments = comments
    reg.save()

    if st == "APPROVED":
        work_mins = max(0, js_round((reg.requested_check_out - reg.requested_check_in).total_seconds() / 60.0))
        AttendanceLog.objects.update_or_create(
            employee=reg.employee,
            punch_date=reg.punch_date,
            defaults={
                "check_in_time": reg.requested_check_in,
                "check_out_time": reg.requested_check_out,
                "total_work_minutes": work_mins,
                "status": "PRESENT",
                "notes": "Regularized by Manager/HR",
            },
        )
    return Response({"success": True, "message": f"Regularization request {st.lower()} successfully"})


# ============================================================
# ENTERPRISE HUB (GEOFENCES, HOLIDAYS, ANNOUNCEMENTS, DOCUMENTS)
# ============================================================
@api_view(["GET"])
@permission_classes([AllowAny])
def enterprise_geofences(request):
    rows = [
        {
            "id": str(g.id),
            "name": g.name,
            "code": g.code,
            "latitude": float(g.latitude),
            "longitude": float(g.longitude),
            "radius_meters": g.radius_meters,
            "city": g.city,
            "state": g.state,
            "address": g.address,
            "is_active": g.is_active,
        }
        for g in OfficeGeofence.objects.filter(is_active=True).order_by("id")
    ]
    return Response({"success": True, "data": rows})


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def enterprise_holidays(request):
    if request.method == "GET":
        year = request.GET.get("year")
        qs = CompanyHoliday.objects.all()
        if year and str(year).isdigit():
            qs = qs.filter(year=int(year))
        rows = [
            {
                "id": str(h.id),
                "name": h.holiday_name,
                "holiday_name": h.holiday_name,
                "holiday_date": iso_date(h.holiday_date),
                "day_of_week": h.day_of_week,
                "type": h.holiday_type,
                "holiday_type": h.holiday_type,
                "description": h.description,
                "year": h.year,
                "is_paid": h.is_paid,
                "state_code": h.state_code,
            }
            for h in qs.order_by("holiday_date")
        ]
        return Response({"success": True, "data": rows})

    if _role(request) not in ("ADMIN", "HR"):
        return Response({"error": "Only Admin or HR can manage holidays"}, status=403)
    d = request.data
    name = d.get("name") or d.get("holidayName") or d.get("holiday_name")
    date_str = d.get("date") or d.get("holidayDate") or d.get("holiday_date")
    if not name or not date_str:
        return Response({"success": False, "error": "Holiday name and date are required"}, status=400)
    dt = datetime.date.fromisoformat(str(date_str).split("T")[0])
    h, _ = CompanyHoliday.objects.update_or_create(
        holiday_date=dt,
        defaults={
            "holiday_name": name,
            "day_of_week": dt.strftime("%A"),
            "holiday_type": d.get("type") or d.get("holidayType") or "NATIONAL",
            "description": d.get("description") or "",
            "year": dt.year,
            "is_paid": bool(d.get("isPaid", True)),
            "state_code": d.get("stateCode") or "ALL",
        },
    )
    return Response({
        "success": True,
        "data": {"id": str(h.id), "name": h.holiday_name, "holiday_name": h.holiday_name, "holiday_date": iso_date(h.holiday_date), "type": h.holiday_type},
        "message": "Holiday added successfully",
    }, status=201)


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def enterprise_announcements(request):
    if request.method == "GET":
        now = timezone.now()
        qs = CompanyAnnouncement.objects.select_related("created_by").filter(is_published=True).filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=now)
        )
        rows = [
            {
                "id": str(a.id),
                "title": a.title,
                "content": a.content,
                "category": a.category,
                "priority": a.priority,
                "first_name": a.created_by.first_name if a.created_by else "Admin",
                "last_name": a.created_by.last_name if a.created_by else "",
                "employee_code": a.created_by.employee_code if a.created_by else "SH-001",
                "published_at": iso_dt(a.published_at),
                "expires_at": iso_dt(a.expires_at),
            }
            for a in qs
        ]
        return Response({"success": True, "data": rows})

    if _role(request) not in ("ADMIN", "HR"):
        return Response({"error": "Only Admin or HR can publish announcements"}, status=403)
    d = request.data
    if not d.get("title") or not d.get("content"):
        return Response({"success": False, "error": "Title and content are required"}, status=400)
    a = CompanyAnnouncement.objects.create(
        title=d["title"],
        content=d["content"],
        category=d.get("category") or "GENERAL",
        priority=d.get("priority") or "NORMAL",
        created_by=request.user.employee,
        expires_at=d.get("expiresAt") or None,
    )
    return Response({"success": True, "data": {"id": str(a.id), "title": a.title}, "message": "Announcement published successfully"}, status=201)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def enterprise_documents(request):
    cat = request.GET.get("category")
    qs = CompanyDocument.objects.filter(is_active=True)
    if cat:
        qs = qs.filter(category__iexact=cat)
    rows = [
        {
            "id": str(doc.id),
            "title": doc.title,
            "description": doc.description,
            "category": doc.category,
            "file_name": doc.file_name,
            "file_url": doc.file_url,
            "file_size_kb": doc.file_size_kb,
            "version": doc.version,
        }
        for doc in qs.order_by("category", "title")
    ]
    return Response({"success": True, "data": rows})
