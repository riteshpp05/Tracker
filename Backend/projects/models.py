import uuid
from django.db import models


class ClientMaster(models.Model):
    client_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    client_code = models.CharField(max_length=50, unique=True)
    client_name = models.CharField(max_length=200)
    contact_person = models.CharField(max_length=150, blank=True, null=True)
    contact_email = models.CharField(max_length=150, blank=True, null=True)
    contact_phone = models.CharField(max_length=40, blank=True, null=True)
    address = models.TextField(blank=True, null=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "client_master"


class ProjectStatus(models.Model):
    name = models.CharField(max_length=80, unique=True)

    class Meta:
        db_table = "project_status"


class ProjectMaster(models.Model):
    project_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project_name = models.CharField(max_length=200)
    zoho_crm_code = models.CharField(max_length=100, unique=True, null=True, blank=True)
    client = models.ForeignKey(
        ClientMaster, on_delete=models.SET_NULL, null=True, blank=True, db_column="client_id"
    )
    status = models.ForeignKey(
        ProjectStatus, on_delete=models.PROTECT, db_column="status"
    )
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    billable_hours = models.IntegerField(default=0)  # Stored in integer MINUTES
    description = models.TextField(blank=True, null=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "project_master"


class ProjectManagerAssignment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        ProjectMaster, on_delete=models.CASCADE, db_column="project_id", related_name="manager_assignments"
    )
    manager = models.ForeignKey(
        "accounts.Employee", on_delete=models.CASCADE, db_column="manager_id", related_name="managed_projects"
    )
    assigned_by = models.ForeignKey(
        "accounts.Employee",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="assigned_by",
        related_name="project_manager_grants",
    )
    is_active = models.BooleanField(default=True)
    assigned_at = models.DateTimeField(auto_now_add=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "project_manager_assignment"
        unique_together = ("project", "manager")


class ProjectAssignment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        ProjectMaster, on_delete=models.CASCADE, db_column="project_id", related_name="assignments"
    )
    employee = models.ForeignKey(
        "accounts.Employee",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        db_column="employee_id",
        related_name="project_assignments",
    )
    manager = models.ForeignKey(
        "accounts.Employee",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="manager_id",
        related_name="supervised_project_assignments",
    )
    role_in_project = models.CharField(max_length=100, default="Contributor", blank=True)
    is_active = models.BooleanField(default=True)
    assigned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "project_assignments"


class TicketStatus(models.Model):
    name = models.CharField(max_length=80, unique=True)

    class Meta:
        db_table = "ticket_status"


class TicketMaster(models.Model):
    ticket_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ticket_name = models.CharField(max_length=255)
    zoho_crm_code = models.CharField(max_length=100, unique=True, null=True, blank=True)
    project = models.ForeignKey(
        ProjectMaster, on_delete=models.CASCADE, db_column="project_id", related_name="tickets"
    )
    status = models.ForeignKey(TicketStatus, on_delete=models.PROTECT, db_column="status")
    estimated_hours = models.IntegerField(default=0)  # Stored in integer MINUTES
    approved_hours = models.IntegerField(default=0)   # Stored in integer MINUTES
    billable_hours = models.IntegerField(default=0)   # Stored in integer MINUTES
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    description = models.TextField(blank=True, null=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "ticket_master"


class TicketAssignment(models.Model):
    ticket_assignments_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ticket = models.ForeignKey(
        TicketMaster, on_delete=models.CASCADE, db_column="ticket_id", related_name="employee_assignments"
    )
    project = models.ForeignKey(
        ProjectMaster, on_delete=models.CASCADE, db_column="project_id", related_name="ticket_assignments"
    )
    client = models.ForeignKey(
        ClientMaster, on_delete=models.SET_NULL, null=True, blank=True, db_column="client_id"
    )
    employee = models.ForeignKey(
        "accounts.Employee", on_delete=models.CASCADE, db_column="employee_id", related_name="ticket_assignments"
    )
    assigned_by = models.ForeignKey(
        "accounts.Employee",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="assigned_by",
        related_name="created_ticket_assignments",
    )
    billable_hours = models.IntegerField(default=0)  # Minutes
    assign_start_date = models.DateField(null=True, blank=True)
    assign_end_date = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "ticket_assignments"


class TicketManagerScope(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ticket = models.ForeignKey(
        TicketMaster, on_delete=models.CASCADE, db_column="ticket_id", related_name="manager_scopes"
    )
    project = models.ForeignKey(
        ProjectMaster, on_delete=models.CASCADE, db_column="project_id", related_name="ticket_manager_scopes"
    )
    client = models.ForeignKey(
        ClientMaster, on_delete=models.SET_NULL, null=True, blank=True, db_column="client_id"
    )
    manager = models.ForeignKey(
        "accounts.Employee", on_delete=models.CASCADE, db_column="manager_id", related_name="ticket_manager_scopes"
    )
    assigned_by = models.ForeignKey(
        "accounts.Employee",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="assigned_by",
        related_name="created_manager_scopes",
    )
    billable_hours = models.IntegerField(default=0)  # Minutes
    assign_start_date = models.DateField(null=True, blank=True)
    assign_end_date = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "ticket_manager_scope"


class TicketHoursUpdateHistory(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ticket = models.ForeignKey(
        TicketMaster, on_delete=models.CASCADE, db_column="ticket_id", related_name="hours_requests"
    )
    requested_by = models.ForeignKey(
        "accounts.Employee", on_delete=models.CASCADE, db_column="requested_by", related_name="requested_ticket_hours"
    )
    reviewed_by = models.ForeignKey(
        "accounts.Employee",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="reviewed_by",
        related_name="reviewed_ticket_hours",
    )
    old_estimated_hours = models.IntegerField(default=0)
    new_estimated_hours = models.IntegerField(default=0)
    old_approved_hours = models.IntegerField(default=0)
    new_approved_hours = models.IntegerField(default=0)
    old_billable_hours = models.IntegerField(default=0)
    new_billable_hours = models.IntegerField(default=0)
    reason = models.TextField(blank=True, default="")
    status = models.CharField(max_length=30, default="PENDING")
    review_notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "ticket_hours_update_history"


class TaskMaster(models.Model):
    task_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    task = models.CharField(max_length=255)
    department = models.ForeignKey(
        "accounts.Department", on_delete=models.SET_NULL, null=True, blank=True, db_column="department"
    )
    internal_project = models.BooleanField(default=False)
    description = models.TextField(blank=True, null=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "task_master"
