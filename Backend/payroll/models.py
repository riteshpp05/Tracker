import uuid
from django.db import models


class PayrollComponent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField(max_length=50, unique=True)
    name = models.CharField(max_length=150)
    component_type = models.CharField(max_length=40)  # EARNING | DEDUCTION | EMPLOYER_CONTRIBUTION
    calculation_type = models.CharField(max_length=40, default="FIXED")  # FIXED | PERCENTAGE
    percentage_of = models.CharField(max_length=50, blank=True, null=True)
    percentage_value = models.DecimalField(max_digits=7, decimal_places=4, default=0)
    default_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    is_taxable = models.BooleanField(default=True)
    is_pf_wage = models.BooleanField(default=False)
    is_esic_wage = models.BooleanField(default=False)
    is_statutory = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    display_order = models.IntegerField(default=1)

    class Meta:
        db_table = "payroll_components"
        ordering = ["display_order", "code"]


class SalaryStructure(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField(max_length=50, unique=True)
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "salary_structures"


class SalaryStructureItem(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    structure = models.ForeignKey(
        SalaryStructure, on_delete=models.CASCADE, db_column="structure_id", related_name="items"
    )
    component = models.ForeignKey(
        PayrollComponent, on_delete=models.CASCADE, db_column="component_id"
    )
    calculation_type = models.CharField(max_length=40, default="FIXED")
    value = models.DecimalField(max_digits=12, decimal_places=4, default=0)
    display_order = models.IntegerField(default=1)

    class Meta:
        db_table = "salary_structure_items"
        unique_together = ("structure", "component")


class PayrollLocationPolicy(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField(max_length=60, unique=True)
    name = models.CharField(max_length=150)
    state_code = models.CharField(max_length=20, default="MH")
    city = models.CharField(max_length=100, default="Pune", blank=True)
    address = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)

    basic_calculation_mode = models.CharField(max_length=40, default="PERCENT_OF_NET")
    basic_percent_of_net = models.DecimalField(max_digits=6, decimal_places=2, default=50.0)
    basic_fixed_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    da_fixed_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    hra_percent_of_basic_da = models.DecimalField(max_digits=6, decimal_places=2, default=5.0)

    washing_allowance = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    education_allowance = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    conveyance_allowance = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    medical_allowance = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    books_periodicals = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    special_allowance_mode = models.CharField(max_length=30, default="RESIDUAL")

    pf_ceiling_mode = models.CharField(max_length=20, default="15000")
    employee_pf_rate = models.DecimalField(max_digits=6, decimal_places=4, default=0.12)
    employer_pf_rate = models.DecimalField(max_digits=6, decimal_places=4, default=0.13)
    bonus_rate = models.DecimalField(max_digits=6, decimal_places=4, default=0.0833)
    gratuity_rate = models.DecimalField(max_digits=6, decimal_places=4, default=0.0481)

    esic_applicable = models.BooleanField(default=True)
    esic_employee_rate = models.DecimalField(max_digits=6, decimal_places=4, default=0.0075)
    esic_employer_rate = models.DecimalField(max_digits=6, decimal_places=4, default=0.0325)
    esic_wage_limit = models.DecimalField(max_digits=12, decimal_places=2, default=21000)

    pt_applicable = models.BooleanField(default=True)
    pt_slabs_override_json = models.JSONField(null=True, blank=True)

    version = models.IntegerField(default=1)
    effective_from = models.DateField(null=True, blank=True)
    effective_to = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True, default="")
    updated_by = models.CharField(max_length=120, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "payroll_location_policies"


class PayrollLocationPolicyHistory(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    policy = models.ForeignKey(
        PayrollLocationPolicy, on_delete=models.CASCADE, db_column="policy_id", related_name="history"
    )
    version = models.IntegerField(default=1)
    snapshot_json = models.JSONField()
    changed_by = models.CharField(max_length=120, blank=True, null=True)
    change_reason = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "payroll_location_policy_history"
        ordering = ["-version", "-created_at"]


class EmployeeSalaryAssignment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.ForeignKey(
        "accounts.Employee",
        on_delete=models.CASCADE,
        db_column="employee_id",
        related_name="salary_assignments",
    )
    structure = models.ForeignKey(
        SalaryStructure, on_delete=models.SET_NULL, null=True, blank=True, db_column="structure_id"
    )
    location_policy = models.ForeignKey(
        PayrollLocationPolicy,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="location_policy_id",
    )
    calculation_mode = models.CharField(max_length=40, default="MODE_B_CTC_TO_NET")
    annual_ctc = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    monthly_gross = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    net_take_home_monthly = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    basic_monthly = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    da_monthly = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    hra_monthly = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    conveyance_monthly = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    special_allowance_monthly = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    washing_allowance_monthly = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    education_allowance_monthly = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    medical_allowance_monthly = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    books_periodicals_monthly = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    bonus_monthly = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    effective_from = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "employee_salary_assignments"


class PayrollStatutoryConfig(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    config_key = models.CharField(max_length=80, unique=True)
    config_value = models.JSONField()
    description = models.TextField(blank=True, default="")
    effective_from = models.DateField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "payroll_statutory_configs"


class PayrollRun(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    run_code = models.CharField(max_length=60, unique=True)
    month = models.IntegerField()
    year = models.IntegerField()
    pay_period_start = models.DateField()
    pay_period_end = models.DateField()
    status = models.CharField(max_length=30, default="DRAFT")

    total_employees = models.IntegerField(default=0)
    total_gross_earnings = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    total_deductions = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    total_employer_contributions = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    total_net_pay = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    total_ctc = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    total_pf_employee = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    total_pf_employer = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    total_esic_employee = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    total_esic_employer = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    total_pt = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    total_tds = models.DecimalField(max_digits=16, decimal_places=2, default=0)

    prepared_by = models.CharField(max_length=120, blank=True, null=True)
    submitted_by = models.CharField(max_length=120, blank=True, null=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.CharField(max_length=120, blank=True, null=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    finalized_by = models.CharField(max_length=120, blank=True, null=True)
    finalized_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    payment_reference = models.CharField(max_length=120, blank=True, null=True)
    payment_mode = models.CharField(max_length=40, blank=True, null=True)
    notes = models.TextField(blank=True, null=True)
    approval_notes = models.TextField(blank=True, null=True)
    rejection_reason = models.TextField(blank=True, null=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "payroll_runs"
        ordering = ["-year", "-month", "-created_at"]


class SalarySlip(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    payroll_run = models.ForeignKey(
        PayrollRun, on_delete=models.CASCADE, db_column="payroll_run_id", related_name="slips"
    )
    employee = models.ForeignKey(
        "accounts.Employee", on_delete=models.CASCADE, db_column="employee_id", related_name="salary_slips"
    )
    slip_number = models.CharField(max_length=80, unique=True)
    month = models.IntegerField()
    year = models.IntegerField()
    working_days_in_month = models.DecimalField(max_digits=5, decimal_places=1, default=30)
    days_worked = models.DecimalField(max_digits=5, decimal_places=1, default=30)
    paid_days = models.DecimalField(max_digits=5, decimal_places=1, default=30)
    lop_days = models.DecimalField(max_digits=5, decimal_places=1, default=0)

    annual_ctc = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    monthly_ctc = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    basic_pay = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    da_pay = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    hra_pay = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    conveyance_pay = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    special_allowance = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    washing_allowance = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    education_allowance = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    medical_allowance = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    books_periodicals = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    bonus_pay = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    other_earnings = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    gross_earnings = models.DecimalField(max_digits=14, decimal_places=2, default=0)

    epf_employee = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    vpf_employee = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    esic_employee = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    professional_tax = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    tds_deduction = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    lwf_employee = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    other_deductions = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    total_deductions = models.DecimalField(max_digits=14, decimal_places=2, default=0)

    net_pay = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    rounded_net_pay = models.IntegerField(default=0)

    epf_employer = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    eps_employer = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    edli_employer = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    epf_admin_charges = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    esic_employer = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    gratuity_employer = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    total_employer_contributions = models.DecimalField(max_digits=14, decimal_places=2, default=0)

    calculation_mode = models.CharField(max_length=40, default="MODE_B_CTC_TO_NET")
    is_zero_variance_verified = models.BooleanField(default=True)
    policy_snapshot_json = models.JSONField(null=True, blank=True)
    calculation_breakdown_json = models.JSONField(null=True, blank=True)
    validation_warnings_json = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=30, default="DRAFT")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "salary_slips"
        ordering = ["-year", "-month"]


class SalarySlipItem(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    salary_slip = models.ForeignKey(
        SalarySlip, on_delete=models.CASCADE, db_column="salary_slip_id", related_name="items"
    )
    component_code = models.CharField(max_length=50)
    component_name = models.CharField(max_length=150)
    component_type = models.CharField(max_length=40)
    amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    display_order = models.IntegerField(default=1)

    class Meta:
        db_table = "salary_slip_items"
        ordering = ["display_order"]


class PayrollAuditLog(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    payroll_run = models.ForeignKey(
        PayrollRun, on_delete=models.CASCADE, null=True, blank=True, db_column="payroll_run_id", related_name="audit_logs"
    )
    salary_slip = models.ForeignKey(
        SalarySlip, on_delete=models.SET_NULL, null=True, blank=True, db_column="salary_slip_id"
    )
    employee = models.ForeignKey(
        "accounts.Employee", on_delete=models.SET_NULL, null=True, blank=True, db_column="employee_id"
    )
    action = models.CharField(max_length=80)
    actor_id = models.CharField(max_length=120, blank=True, null=True)
    actor_name = models.CharField(max_length=150, blank=True, null=True)
    actor_role = models.CharField(max_length=50, blank=True, null=True)
    previous_status = models.CharField(max_length=30, blank=True, null=True)
    new_status = models.CharField(max_length=30, blank=True, null=True)
    details_json = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "payroll_audit_logs"
        ordering = ["-created_at"]


class PayrollImportStaging(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    batch_id = models.CharField(max_length=80, db_index=True)
    file_name = models.CharField(max_length=255, blank=True, default="upload.csv")
    row_number = models.IntegerField(default=1)
    raw_data_json = models.JSONField(default=dict)
    mapped_data_json = models.JSONField(null=True, blank=True)
    validation_status = models.CharField(max_length=30, default="VALID")
    validation_messages_json = models.JSONField(default=list)
    import_status = models.CharField(max_length=30, default="STAGED")
    uploaded_by = models.CharField(max_length=120, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "payroll_import_staging"
        ordering = ["row_number"]
