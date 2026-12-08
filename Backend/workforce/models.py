import uuid
from django.db import models


class LeaveType(models.Model):
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True, default="")
    default_days_per_year = models.DecimalField(max_digits=5, decimal_places=1, default=12)
    is_paid = models.BooleanField(default=True)
    carry_forward = models.BooleanField(default=False)
    max_carry_forward = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "leave_types"


class LeaveBalance(models.Model):
    employee = models.ForeignKey(
        "accounts.Employee", on_delete=models.CASCADE, db_column="employee_id", related_name="leave_balances"
    )
    leave_type = models.ForeignKey(LeaveType, on_delete=models.CASCADE, db_column="leave_type_id")
    year = models.IntegerField()
    allocated_days = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    used_days = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    pending_days = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    remaining_days = models.DecimalField(max_digits=5, decimal_places=1, default=0)

    class Meta:
        db_table = "leave_balances"
        unique_together = ("employee", "leave_type", "year")


class LeaveRequest(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(
        "accounts.Employee", on_delete=models.CASCADE, db_column="employee_id", related_name="leave_requests"
    )
    leave_type = models.ForeignKey(LeaveType, on_delete=models.PROTECT, db_column="leave_type_id")
    start_date = models.DateField()
    end_date = models.DateField()
    total_days = models.DecimalField(max_digits=5, decimal_places=1, default=1)
    reason = models.TextField(blank=True, default="")
    status = models.CharField(max_length=30, default="Pending")
    approved_by = models.ForeignKey(
        "accounts.Employee",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="approved_by",
        related_name="reviewed_leaves",
    )
    approval_comments = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "leave_requests"
        ordering = ["-created_at"]


class TravelRequest(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(
        "accounts.Employee", on_delete=models.CASCADE, db_column="employee_id", related_name="travel_requests"
    )
    destination = models.CharField(max_length=200)
    purpose = models.TextField(blank=True, default="")
    travel_mode = models.CharField(max_length=50, default="Flight")
    departure_date = models.DateField()
    return_date = models.DateField()
    estimated_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    advance_required = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    status = models.CharField(max_length=30, default="Pending")
    approved_by = models.ForeignKey(
        "accounts.Employee",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="approved_by",
        related_name="reviewed_travel",
    )
    comments = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "travel_requests"
        ordering = ["-created_at"]


class ExpenseClaim(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(
        "accounts.Employee", on_delete=models.CASCADE, db_column="employee_id", related_name="expense_claims"
    )
    category = models.CharField(max_length=80)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=10, default="INR")
    expense_date = models.DateField()
    description = models.TextField(blank=True, default="")
    receipt_url = models.CharField(max_length=255, blank=True, null=True)
    project = models.ForeignKey(
        "projects.ProjectMaster", on_delete=models.SET_NULL, null=True, blank=True, db_column="project_id"
    )
    status = models.CharField(max_length=30, default="Pending")
    approved_by = models.ForeignKey(
        "accounts.Employee",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="approved_by",
        related_name="reviewed_expenses",
    )
    comments = models.TextField(blank=True, default="")
    reimbursement_status = models.CharField(max_length=30, default="Pending")
    reimbursed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "expense_claims"
        ordering = ["-created_at"]


class OfficeGeofence(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=200)
    code = models.CharField(max_length=60, unique=True)
    latitude = models.DecimalField(max_digits=10, decimal_places=7)
    longitude = models.DecimalField(max_digits=10, decimal_places=7)
    radius_meters = models.IntegerField(default=500)
    city = models.CharField(max_length=100, default="Pune")
    state = models.CharField(max_length=100, default="Maharashtra")
    address = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "office_geofences"


class AttendanceLog(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(
        "accounts.Employee", on_delete=models.CASCADE, db_column="employee_id", related_name="attendance_logs"
    )
    punch_date = models.DateField()
    check_in_time = models.DateTimeField(null=True, blank=True)
    check_out_time = models.DateTimeField(null=True, blank=True)
    check_in_latitude = models.DecimalField(max_digits=10, decimal_places=7, null=True, blank=True)
    check_in_longitude = models.DecimalField(max_digits=10, decimal_places=7, null=True, blank=True)
    check_in_address = models.TextField(blank=True, null=True)
    check_out_latitude = models.DecimalField(max_digits=10, decimal_places=7, null=True, blank=True)
    check_out_longitude = models.DecimalField(max_digits=10, decimal_places=7, null=True, blank=True)
    check_out_address = models.TextField(blank=True, null=True)
    is_geofence_compliant = models.BooleanField(default=True)
    work_mode = models.CharField(max_length=30, default="OFFICE")
    status = models.CharField(max_length=30, default="PRESENT")
    total_work_minutes = models.IntegerField(default=0)
    total_break_minutes = models.IntegerField(default=0)
    ip_address = models.CharField(max_length=64, blank=True, null=True)
    notes = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "attendance_logs"
        unique_together = ("employee", "punch_date")
        ordering = ["-punch_date"]


class AttendanceBreak(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    attendance = models.ForeignKey(
        AttendanceLog, on_delete=models.CASCADE, db_column="attendance_id", related_name="breaks"
    )
    break_type = models.CharField(max_length=30, default="TEA")
    break_start = models.DateTimeField(auto_now_add=True)
    break_end = models.DateTimeField(null=True, blank=True)
    duration_minutes = models.IntegerField(default=0)

    class Meta:
        db_table = "attendance_breaks"


class AttendanceRegularization(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(
        "accounts.Employee", on_delete=models.CASCADE, db_column="employee_id", related_name="regularizations"
    )
    punch_date = models.DateField()
    requested_check_in = models.DateTimeField()
    requested_check_out = models.DateTimeField()
    reason = models.TextField()
    status = models.CharField(max_length=30, default="PENDING")
    reviewed_by = models.ForeignKey(
        "accounts.Employee",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="reviewed_by",
        related_name="reviewed_regularizations",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewer_comments = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "attendance_regularizations"
        ordering = ["-created_at"]


class CompanyHoliday(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    holiday_name = models.CharField(max_length=200)
    holiday_date = models.DateField(unique=True)
    day_of_week = models.CharField(max_length=20, blank=True, default="")
    holiday_type = models.CharField(max_length=40, default="NATIONAL")
    description = models.TextField(blank=True, default="")
    year = models.IntegerField(default=2026)
    is_paid = models.BooleanField(default=True)
    state_code = models.CharField(max_length=20, default="ALL", blank=True)

    class Meta:
        db_table = "company_holidays"
        ordering = ["holiday_date"]


class CompanyAnnouncement(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=255)
    content = models.TextField()
    category = models.CharField(max_length=50, default="GENERAL")
    priority = models.CharField(max_length=30, default="NORMAL")
    created_by = models.ForeignKey(
        "accounts.Employee", on_delete=models.SET_NULL, null=True, blank=True, db_column="created_by"
    )
    is_published = models.BooleanField(default=True)
    published_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "company_announcements"
        ordering = ["-published_at"]


class CompanyDocument(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    category = models.CharField(max_length=50, default="POLICY")
    file_name = models.CharField(max_length=255)
    file_url = models.CharField(max_length=255)
    file_size_kb = models.IntegerField(default=100)
    version = models.CharField(max_length=20, default="2026.1")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "company_documents"
