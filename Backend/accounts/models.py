import uuid
from django.db import models


class Organization(models.Model):
    org_code = models.CharField(max_length=32, unique=True, default="SIPL")
    name = models.CharField(max_length=200)
    legal_name = models.CharField(max_length=255, blank=True, default="")
    gstin = models.CharField(max_length=20, blank=True, default="")
    pan = models.CharField(max_length=20, blank=True, default="")
    tan = models.CharField(max_length=20, blank=True, default="")
    pf_establishment_code = models.CharField(max_length=50, blank=True, default="")
    esic_employer_code = models.CharField(max_length=50, blank=True, default="")
    pt_registration_number = models.CharField(max_length=50, blank=True, default="")
    address = models.TextField(blank=True, default="")
    city = models.CharField(max_length=100, blank=True, default="Pune")
    state = models.CharField(max_length=100, blank=True, default="Maharashtra")
    pincode = models.CharField(max_length=20, blank=True, default="")
    email = models.CharField(max_length=150, blank=True, default="")
    phone = models.CharField(max_length=40, blank=True, default="")
    website = models.CharField(max_length=200, blank=True, default="")
    logo_url = models.CharField(max_length=255, blank=True, null=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "organizations"


class CompanySettings(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, null=True, blank=True)
    company_name = models.CharField(max_length=200, default="Shende Industries Pvt. Ltd.")
    working_hours_per_day = models.DecimalField(max_digits=4, decimal_places=2, default=8.0)
    working_days_per_week = models.IntegerField(default=5)
    timesheet_submission_day = models.CharField(max_length=20, default="Friday")
    auto_approve_timesheets = models.BooleanField(default=False)
    require_manager_approval = models.BooleanField(default=True)
    fiscal_year_start_month = models.IntegerField(default=4)
    default_currency = models.CharField(max_length=10, default="INR")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "company_settings"


class UserRole(models.Model):
    name = models.CharField(max_length=50, unique=True)

    class Meta:
        db_table = "user_roles"

    def __str__(self):
        return self.name


class Permission(models.Model):
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True, default="")

    class Meta:
        db_table = "permissions"


class RolePermission(models.Model):
    role = models.ForeignKey(UserRole, on_delete=models.CASCADE)
    permission = models.ForeignKey(Permission, on_delete=models.CASCADE)

    class Meta:
        db_table = "role_permissions"
        unique_together = ("role", "permission")


class Department(models.Model):
    name = models.CharField(max_length=120, unique=True)
    description = models.TextField(blank=True, default="")

    class Meta:
        db_table = "departments"

    def __str__(self):
        return self.name


class Designation(models.Model):
    name = models.CharField(max_length=120, unique=True)
    level = models.IntegerField(default=1)

    class Meta:
        db_table = "designations"


class Employee(models.Model):
    employee_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee_code = models.CharField(max_length=32, unique=True)
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    email = models.EmailField(unique=True)
    password = models.CharField(max_length=255)
    role = models.ForeignKey(UserRole, on_delete=models.PROTECT, db_column="role")
    department = models.ForeignKey(
        Department, on_delete=models.SET_NULL, null=True, blank=True, db_column="department"
    )
    designation = models.CharField(max_length=150, blank=True, null=True)
    module_manager = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="module_manager_id",
        related_name="direct_reports",
    )
    reporting_manager = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="reporting_manager_id",
        related_name="subordinates",
    )
    phone = models.CharField(max_length=30, blank=True, null=True)
    gender = models.CharField(max_length=20, default="Male")
    date_of_birth = models.DateField(null=True, blank=True)
    joining_date = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    # Payroll & Statutory fields (PatilOne v2 / v3)
    uan_number = models.CharField(max_length=32, blank=True, null=True)
    pf_number = models.CharField(max_length=50, blank=True, null=True)
    esic_number = models.CharField(max_length=32, blank=True, null=True)
    pan_number = models.CharField(max_length=20, blank=True, null=True)
    bank_account_number = models.CharField(max_length=40, blank=True, null=True)
    bank_name = models.CharField(max_length=120, blank=True, null=True)
    ifsc_code = models.CharField(max_length=20, blank=True, null=True)
    bank_branch = models.CharField(max_length=120, blank=True, null=True)
    work_location = models.CharField(max_length=120, default="Pune Baner HQ", blank=True)
    work_state = models.CharField(max_length=80, default="Maharashtra", blank=True)
    location_policy = models.ForeignKey(
        "payroll.PayrollLocationPolicy",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="location_policy_id",
        related_name="employees",
    )
    calculation_mode = models.CharField(max_length=40, default="MODE_B_CTC_TO_NET")
    net_take_home_monthly = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    pf_ceiling_mode = models.CharField(max_length=20, default="15000")
    pf_capped_at_15k = models.BooleanField(default=True)
    pf_applicable = models.BooleanField(default=True)
    esic_applicable = models.BooleanField(default=True)
    pt_applicable = models.BooleanField(default=True)
    lwf_applicable = models.BooleanField(default=False)
    pt_state = models.CharField(max_length=80, default="Maharashtra")
    tax_regime = models.CharField(max_length=20, default="NEW")
    vpf_monthly_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    is_post_2014_epf_joiner = models.BooleanField(default=True)
    employment_status = models.CharField(max_length=30, default="ACTIVE")
    onboarding_source = models.CharField(max_length=40, blank=True, null=True)
    date_of_exit = models.DateField(null=True, blank=True)
    avatar_url = models.CharField(max_length=255, blank=True, null=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "employees"

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip()

    def __str__(self):
        return f"{self.employee_code} - {self.full_name}"
