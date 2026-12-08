import uuid
from django.db import models


class TimesheetStatus(models.Model):
    name = models.CharField(max_length=80, unique=True)

    class Meta:
        db_table = "timesheet_status"

    def __str__(self):
        return self.name


class DailyTimesheetEntry(models.Model):
    entry_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(
        "accounts.Employee",
        on_delete=models.CASCADE,
        db_column="employee_id",
        related_name="timesheet_entries",
    )
    manager = models.ForeignKey(
        "accounts.Employee",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="manager_id",
        related_name="managed_timesheet_entries",
    )
    client = models.ForeignKey(
        "projects.ClientMaster",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="client_id",
    )
    project = models.ForeignKey(
        "projects.ProjectMaster",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="project_id",
    )
    ticket = models.ForeignKey(
        "projects.TicketMaster",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="ticket_id",
    )
    task = models.ForeignKey(
        "projects.TaskMaster",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="task_id",
    )
    ticket_assign = models.ForeignKey(
        "projects.TicketAssignment",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="ticket_assign_id",
    )
    ticket_manager_assign = models.ForeignKey(
        "projects.TicketManagerScope",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="ticket_manager_assign_id",
    )
    entry_date = models.DateField()
    week_start_date = models.DateField()
    week_end_date = models.DateField()
    total_hours = models.IntegerField(default=0)         # Stored in integer MINUTES
    billable_hours = models.IntegerField(default=0)      # Stored in integer MINUTES
    non_billable_hours = models.IntegerField(default=0)  # Stored in integer MINUTES
    description = models.TextField(blank=True, default="")
    ticket_number = models.CharField(max_length=120, blank=True, null=True)
    status = models.ForeignKey(TimesheetStatus, on_delete=models.PROTECT, db_column="status")
    submitted_at = models.DateTimeField(null=True, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(
        "accounts.Employee",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="approved_by",
        related_name="approved_timesheets",
    )
    rejected_at = models.DateTimeField(null=True, blank=True)
    rejected_by = models.ForeignKey(
        "accounts.Employee",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="rejected_by",
        related_name="rejected_timesheets",
    )
    rejection_reason = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "daily_timesheet_entries"
        ordering = ["-entry_date", "-created_at"]
