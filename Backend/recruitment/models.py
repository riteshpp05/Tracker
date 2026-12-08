import uuid
from django.db import models


class RecruitmentJob(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    job_code = models.CharField(max_length=50, unique=True)
    title = models.CharField(max_length=200)
    slug = models.CharField(max_length=220, unique=True, null=True, blank=True)
    department = models.ForeignKey(
        "accounts.Department",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="department_id",
        related_name="recruitment_jobs",
    )
    department_name = models.CharField(max_length=120, blank=True, default="Engineering")
    location = models.CharField(max_length=150, default="Pune, Maharashtra")
    employment_type = models.CharField(max_length=60, default="FULL_TIME")
    experience_min = models.IntegerField(default=2)
    experience_max = models.IntegerField(default=6)
    salary_min = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    salary_max = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    description = models.TextField(blank=True, default="")
    requirements = models.TextField(blank=True, default="")
    openings_count = models.IntegerField(default=1)
    status = models.CharField(max_length=30, default="OPEN")
    created_by = models.ForeignKey(
        "accounts.Employee", on_delete=models.SET_NULL, null=True, blank=True, db_column="created_by"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "recruitment_jobs"
        ordering = ["-created_at"]


class JobPosting(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=200)
    slug = models.CharField(max_length=220, unique=True)
    department = models.ForeignKey(
        "accounts.Department",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="department_id",
        related_name="job_postings",
    )
    location = models.CharField(max_length=150, default="Pune, India")
    employment_type = models.CharField(max_length=60, default="Full-Time")
    experience_range = models.CharField(max_length=80, blank=True, default="2-5 Years")
    salary_range = models.CharField(max_length=120, blank=True, default="Competitive")
    description = models.TextField(blank=True, default="")
    requirements = models.TextField(blank=True, default="")
    responsibilities = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    status = models.CharField(max_length=30, default="Open")
    posted_by = models.ForeignKey(
        "accounts.Employee", on_delete=models.SET_NULL, null=True, blank=True, db_column="posted_by"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "job_postings"
        ordering = ["-created_at"]


class JobApplication(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    job = models.ForeignKey(
        RecruitmentJob, on_delete=models.SET_NULL, null=True, blank=True, db_column="job_id", related_name="applications"
    )
    job_posting = models.ForeignKey(
        JobPosting, on_delete=models.SET_NULL, null=True, blank=True, db_column="job_posting_id"
    )
    tracking_code = models.CharField(max_length=50, unique=True, null=True, blank=True)
    candidate_name = models.CharField(max_length=200)
    candidate_email = models.EmailField()
    candidate_phone = models.CharField(max_length=40, blank=True, null=True)
    experience_years = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    resume_url = models.CharField(max_length=500, blank=True, null=True)
    cover_letter = models.TextField(blank=True, null=True)
    stage = models.CharField(max_length=40, default="SCREENING")
    status = models.CharField(max_length=40, default="Screening")
    interview_notes = models.TextField(blank=True, null=True)
    rating = models.IntegerField(null=True, blank=True)
    onboarded_employee = models.ForeignKey(
        "accounts.Employee",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        db_column="onboarded_employee_id",
        related_name="source_application",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "job_applications"
        ordering = ["-created_at"]


class ContactInquiry(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=200)
    email = models.EmailField()
    phone = models.CharField(max_length=40, blank=True, null=True)
    company = models.CharField(max_length=200, blank=True, null=True)
    subject = models.CharField(max_length=255, blank=True, default="General Inquiry")
    message = models.TextField()
    status = models.CharField(max_length=30, default="New")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "contact_inquiries"
        ordering = ["-created_at"]


class EmployeeStatutoryProfile(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.OneToOneField(
        "accounts.Employee",
        on_delete=models.CASCADE,
        db_column="employee_id",
        related_name="statutory_profile",
    )
    pan_number = models.CharField(max_length=20, blank=True, null=True)
    uan_number = models.CharField(max_length=32, blank=True, null=True)
    esic_number = models.CharField(max_length=32, blank=True, null=True)
    pf_account_number = models.CharField(max_length=50, blank=True, null=True)
    aadhaar_last4 = models.CharField(max_length=8, blank=True, null=True)
    bank_account_number = models.CharField(max_length=40, blank=True, null=True)
    bank_name = models.CharField(max_length=120, blank=True, null=True)
    ifsc_code = models.CharField(max_length=20, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "employee_statutory_profiles"
