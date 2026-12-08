from django.db import transaction
from django.db.models import Sum
from timesheets.models import DailyTimesheetEntry
from projects.models import TicketAssignment, TicketManagerScope

ACTIVE_BILLABLE_STATUSES = [
    "Draft",
    "Submitted",
    "Manager_Approved",
    "Admin_Approved",
    "Partially_Approved",
]
RECALC_STATUSES = ["Draft", "Submitted"]


def recalculate_assignment_entries(assignment_id, assignment_type: str) -> int:
    """Recalculates billable/non-billable split in chronological order for Draft/Submitted entries."""
    if not assignment_id or assignment_type not in ("employee", "manager"):
        return 0

    with transaction.atomic():
        if assignment_type == "manager":
            scope = TicketManagerScope.objects.filter(id=assignment_id).first()
            max_billable = int(scope.billable_hours or 0) if scope else 0
            filter_kwargs = {"ticket_manager_assign_id": assignment_id}
        else:
            assign = TicketAssignment.objects.filter(ticket_assignments_id=assignment_id).first()
            max_billable = int(assign.billable_hours or 0) if assign else 0
            filter_kwargs = {"ticket_assign_id": assignment_id}

        approved_used = (
            DailyTimesheetEntry.objects.filter(
                **filter_kwargs,
                status__name__in=["Manager_Approved", "Admin_Approved", "Partially_Approved"],
            ).aggregate(total=Sum("billable_hours"))["total"]
            or 0
        )

        entries = list(
            DailyTimesheetEntry.objects.filter(
                **filter_kwargs,
                status__name__in=RECALC_STATUSES,
            ).order_by("entry_date", "created_at", "entry_id")
        )

        remaining = max(0, max_billable - int(approved_used))
        updated_count = 0
        for entry in entries:
            total_mins = int(entry.total_hours or 0)
            new_billable = min(total_mins, remaining)
            new_non_billable = max(0, total_mins - new_billable)
            remaining = max(0, remaining - new_billable)
            if entry.billable_hours != new_billable or entry.non_billable_hours != new_non_billable:
                entry.billable_hours = new_billable
                entry.non_billable_hours = new_non_billable
                entry.save(update_fields=["billable_hours", "non_billable_hours", "updated_at"])
            updated_count += 1
        return updated_count


def recalculate_ticket_entries(ticket_id):
    emp_ids = list(
        TicketAssignment.objects.filter(ticket_id=ticket_id, is_active=True).values_list(
            "ticket_assignments_id", flat=True
        )
    )
    mgr_ids = list(
        TicketManagerScope.objects.filter(ticket_id=ticket_id, is_active=True).values_list(
            "id", flat=True
        )
    )
    total_updated = 0
    for aid in emp_ids:
        total_updated += recalculate_assignment_entries(str(aid), "employee")
    for mid in mgr_ids:
        total_updated += recalculate_assignment_entries(str(mid), "manager")
    return {
        "ticketId": str(ticket_id),
        "employeeAssignmentsProcessed": len(emp_ids),
        "managerScopesProcessed": len(mgr_ids),
        "totalEntriesUpdated": total_updated,
    }


def get_affected_entries_summary(assignment_id, assignment_type: str):
    if assignment_type == "manager":
        qs = DailyTimesheetEntry.objects.filter(
            ticket_manager_assign_id=assignment_id,
            status__name__in=RECALC_STATUSES,
        )
    else:
        qs = DailyTimesheetEntry.objects.filter(
            ticket_assign_id=assignment_id,
            status__name__in=RECALC_STATUSES,
        )
    agg = qs.aggregate(
        total_minutes=Sum("total_hours"),
        billable_minutes=Sum("billable_hours"),
        non_billable_minutes=Sum("non_billable_hours"),
    )
    return {
        "assignmentId": str(assignment_id),
        "assignmentType": assignment_type,
        "totalEntries": qs.count(),
        "totalMinutes": int(agg["total_minutes"] or 0),
        "currentBillableMinutes": int(agg["billable_minutes"] or 0),
        "currentNonBillableMinutes": int(agg["non_billable_minutes"] or 0),
    }
