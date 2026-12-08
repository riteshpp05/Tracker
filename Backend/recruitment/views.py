import random
import re
from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from config.authentication import hash_password
from config.permissions import IsAdminOrHR
from config.utils import iso_dt, is_valid_uuid
from accounts.models import Department, Employee, Organization, UserRole
from accounts.views import serialize_employee, _generate_employee_code
from payroll.models import PayrollLocationPolicy, EmployeeSalaryAssignment
from recruitment.models import (
    RecruitmentJob,
    JobPosting,
    JobApplication,
    ContactInquiry,
    EmployeeStatutoryProfile,
)


def _serialize_job(j: RecruitmentJob):
    return {
        "id": str(j.id),
        "job_code": j.job_code,
        "title": j.title,
        "slug": j.slug or str(j.id),
        "department_id": j.department_id,
        "department": j.department.name if j.department else j.department_name,
        "location": j.location,
        "employment_type": j.employment_type,
        "experience_min": j.experience_min,
        "experience_max": j.experience_max,
        "experience_range": f"{j.experience_min}-{j.experience_max} Years",
        "salary_min": float(j.salary_min) if j.salary_min is not None else None,
        "salary_max": float(j.salary_max) if j.salary_max is not None else None,
        "description": j.description,
        "requirements": j.requirements,
        "openings_count": j.openings_count,
        "status": j.status,
        "created_at": iso_dt(j.created_at),
    }


def _serialize_app(a: JobApplication):
    job_obj = a.job
    return {
        "id": str(a.id),
        "job_id": str(a.job_id) if a.job_id else None,
        "job_title": job_obj.title if job_obj else (a.job_posting.title if a.job_posting else "Open Position"),
        "job_code": job_obj.job_code if job_obj else None,
        "department_id": job_obj.department_id if job_obj else None,
        "department": (job_obj.department.name if (job_obj and job_obj.department) else (job_obj.department_name if job_obj else "Engineering")),
        "tracking_code": a.tracking_code,
        "candidate_name": a.candidate_name,
        "candidate_email": a.candidate_email,
        "candidate_phone": a.candidate_phone,
        "experience_years": float(a.experience_years or 0),
        "resume_url": a.resume_url,
        "cover_letter": a.cover_letter,
        "stage": a.stage,
        "status": a.status,
        "interview_notes": a.interview_notes,
        "rating": a.rating,
        "onboarded_employee_id": str(a.onboarded_employee_id) if a.onboarded_employee_id else None,
        "created_at": iso_dt(a.created_at),
        "updated_at": iso_dt(a.updated_at),
    }


# ============================================================
# PUBLIC WEBSITE & CAREERS ENDPOINTS
# ============================================================
@api_view(["GET"])
@permission_classes([AllowAny])
def public_company_info(request):
    org = Organization.objects.first()
    return Response({
        "companyName": org.name if org else "Shende Industries Pvt. Ltd.",
        "orgCode": org.org_code if org else "SIPL",
        "city": org.city if org else "Pune",
        "state": org.state if org else "Maharashtra",
        "email": org.email if org else "careers@shendeindustries.com",
        "website": org.website if org else "https://shendeindustries.com",
        "openPositionsCount": RecruitmentJob.objects.filter(status="OPEN").count(),
    })


@api_view(["GET"])
@permission_classes([AllowAny])
def public_careers_jobs(request):
    jobs = RecruitmentJob.objects.select_related("department").filter(status="OPEN").order_by("job_code")
    return Response([_serialize_job(j) for j in jobs])


@api_view(["GET"])
@permission_classes([AllowAny])
def public_careers_job_detail(request, pk):
    if is_valid_uuid(pk):
        job = RecruitmentJob.objects.select_related("department").filter(id=pk).first()
    else:
        job = RecruitmentJob.objects.select_related("department").filter(slug=pk).first() or RecruitmentJob.objects.select_related("department").filter(job_code__iexact=pk).first()
    if not job:
        return Response({"error": "Job position not found"}, status=404)
    return Response(_serialize_job(job))


@api_view(["POST"])
@permission_classes([AllowAny])
def public_careers_apply(request):
    d = request.data
    job_id = d.get("jobId") or d.get("job_id")
    full_name = (d.get("fullName") or d.get("candidate_name") or d.get("name") or "").strip()
    email = (d.get("email") or d.get("candidate_email") or "").strip().lower()
    if not full_name or not email:
        return Response({"error": "fullName and email are required"}, status=400)

    job = RecruitmentJob.objects.filter(id=job_id).first() if is_valid_uuid(job_id) else RecruitmentJob.objects.filter(status="OPEN").first()
    if not job:
        return Response({"error": "Selected job position is not available"}, status=404)

    if JobApplication.objects.filter(job=job, candidate_email__iexact=email).exists():
        return Response({"error": "You have already applied for this position with this email address."}, status=409)

    while True:
        code = f"APP-2026-{random.randint(1000, 9999)}"
        if not JobApplication.objects.filter(tracking_code=code).exists():
            break

    app = JobApplication.objects.create(
        job=job,
        tracking_code=code,
        candidate_name=full_name,
        candidate_email=email,
        candidate_phone=d.get("phone") or d.get("candidate_phone"),
        experience_years=Decimal(str(d.get("experienceYears") or d.get("experience_years") or 0)),
        resume_url=d.get("resumeUrl") or d.get("resume_url"),
        cover_letter=d.get("coverNote") or d.get("cover_letter") or d.get("coverLetter"),
        stage="SCREENING",
        status="Screening",
    )
    return Response({
        "success": True,
        "message": "Application submitted successfully",
        "applicationId": str(app.id),
        "tracking_code": app.tracking_code,
        "stage": app.stage,
    }, status=201)


@api_view(["GET"])
@permission_classes([AllowAny])
def public_track_application(request, tracking_code):
    app = JobApplication.objects.select_related("job__department").filter(tracking_code__iexact=tracking_code.strip()).first()
    if not app:
        return Response({"error": "Application tracking code not found"}, status=404)
    return Response(_serialize_app(app))


@api_view(["POST"])
@permission_classes([AllowAny])
def public_contact(request):
    d = request.data
    if not d.get("name") or not d.get("email") or not d.get("message"):
        return Response({"error": "name, email, and message are required"}, status=400)
    inq = ContactInquiry.objects.create(
        name=d["name"],
        email=d["email"],
        phone=d.get("phone"),
        company=d.get("company"),
        subject=d.get("subject") or "General Inquiry",
        message=d["message"],
    )
    return Response({"success": True, "id": str(inq.id), "message": "Thank you! Your inquiry has been received."}, status=201)


# ============================================================
# HR RECRUITMENT & 1-CLICK ONBOARDING ENDPOINTS
# ============================================================
@api_view(["GET", "POST"])
@permission_classes([IsAdminOrHR])
def recruitment_jobs(request):
    if request.method == "GET":
        rows = [_serialize_job(j) for j in RecruitmentJob.objects.select_related("department").all()]
        return Response({"jobs": rows, "count": len(rows)})

    d = request.data
    title = (d.get("title") or "").strip()
    if not title:
        return Response({"error": "Job title is required"}, status=400)
    dept_val = d.get("departmentId") or d.get("department")
    dept_obj = (
        Department.objects.filter(id=int(dept_val)).first()
        if dept_val and str(dept_val).isdigit()
        else Department.objects.filter(name__icontains="Engineering").first()
    )
    next_idx = RecruitmentJob.objects.count() + 1
    job_code = d.get("job_code") or f"JOB-2026-{next_idx:03d}"
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-") + f"-{next_idx}"
    j = RecruitmentJob.objects.create(
        job_code=job_code,
        title=title,
        slug=slug,
        department=dept_obj,
        department_name=dept_obj.name if dept_obj else "Engineering",
        location=d.get("location") or "Pune, Maharashtra",
        employment_type=d.get("employmentType") or d.get("employment_type") or "FULL_TIME",
        description=d.get("description") or "",
        requirements=d.get("requirements") or "",
        openings_count=int(d.get("openingsCount") or 1),
        status="OPEN",
        created_by=request.user.employee,
    )
    return Response({"message": "Job created successfully", "job": _serialize_job(j)}, status=201)


@api_view(["PATCH", "PUT"])
@permission_classes([IsAdminOrHR])
def recruitment_job_update(request, pk):
    j = RecruitmentJob.objects.filter(id=pk).first()
    if not j:
        return Response({"error": "Job not found"}, status=404)
    d = request.data
    if "status" in d:
        j.status = str(d["status"]).upper()
    if "title" in d:
        j.title = d["title"]
    if "description" in d:
        j.description = d["description"]
    j.save()
    return Response({"message": "Job updated", "job": _serialize_job(j)})


@api_view(["GET"])
@permission_classes([IsAdminOrHR])
def recruitment_applications(request):
    qs = JobApplication.objects.select_related("job__department", "job_posting").all()
    stage = request.GET.get("stage")
    if stage and stage != "All":
        qs = qs.filter(stage__iexact=stage)
    rows = [_serialize_app(a) for a in qs]
    return Response({"applications": rows, "count": len(rows)})


@api_view(["PATCH", "PUT"])
@permission_classes([IsAdminOrHR])
def update_application_stage(request, pk):
    app = JobApplication.objects.select_related("job__department").filter(id=pk).first()
    if not app:
        return Response({"error": "Application not found"}, status=404)
    new_stage = (request.data.get("stage") or "").upper().strip()
    if not new_stage:
        return Response({"error": "stage is required"}, status=400)
    app.stage = new_stage
    app.status = new_stage.title()
    if "notes" in request.data or "interviewNotes" in request.data:
        app.interview_notes = request.data.get("notes") or request.data.get("interviewNotes")
    app.save()
    return Response({"message": f"Stage updated to {new_stage}", "application": _serialize_app(app)})


@api_view(["POST"])
@permission_classes([IsAdminOrHR])
def onboard_candidate(request, pk):
    app = JobApplication.objects.select_related("job__department").filter(id=pk).first()
    if not app:
        return Response({"error": "Application not found"}, status=404)
    if app.onboarded_employee_id:
        return Response({"error": "Candidate has already been onboarded"}, status=409)

    d = request.data
    parts = app.candidate_name.strip().split()
    first_name = parts[0]
    last_name = " ".join(parts[1:]) if len(parts) > 1 else "Candidate"
    email = app.candidate_email.strip().lower()
    if Employee.objects.filter(email__iexact=email).exists():
        email = f"{email.split('@')[0]}+{random.randint(10,99)}@{email.split('@')[1]}"

    emp_role = UserRole.objects.filter(name__iexact="EMPLOYEE").first()
    dept_val = d.get("departmentId") or (app.job.department_id if app.job else None)
    dept_obj = Department.objects.filter(id=int(dept_val)).first() if dept_val and str(dept_val).isdigit() else Department.objects.first()
    mgr_id = d.get("managerId")
    mgr_obj = Employee.objects.filter(employee_id=mgr_id).first() if is_valid_uuid(mgr_id) else None
    pol_id = d.get("locationPolicyId")
    pol_obj = PayrollLocationPolicy.objects.filter(id=pol_id).first() if is_valid_uuid(pol_id) else PayrollLocationPolicy.objects.filter(is_active=True).first()

    salary_mode = d.get("salaryMode") or "MODE_A_NET_TO_CTC"
    target_net = Decimal(str(d.get("targetNetMonthly") or 26000))
    annual_ctc = Decimal(str(d.get("approvedAnnualCtc") or (float(target_net) * 14)))
    raw_pw = d.get("initialPassword") or "Welcome@Shende2026"

    with transaction.atomic():
        emp_code = _generate_employee_code()
        emp = Employee.objects.create(
            employee_code=emp_code,
            first_name=first_name,
            last_name=last_name,
            email=email,
            password=hash_password(raw_pw),
            role=emp_role,
            department=dept_obj,
            designation=d.get("designation") or (app.job.title if app.job else "Engineer"),
            module_manager=mgr_obj,
            reporting_manager=mgr_obj,
            phone=app.candidate_phone,
            joining_date=timezone.localdate(),
            pan_number=d.get("panNumber"),
            uan_number=d.get("uanNumber"),
            location_policy=pol_obj,
            calculation_mode=salary_mode,
            net_take_home_monthly=target_net,
            onboarding_source="ATS_CAREERS",
            is_active=True,
        )
        EmployeeStatutoryProfile.objects.update_or_create(
            employee=emp,
            defaults={"pan_number": d.get("panNumber"), "uan_number": d.get("uanNumber")},
        )
        EmployeeSalaryAssignment.objects.create(
            employee=emp,
            location_policy=pol_obj,
            calculation_mode=salary_mode,
            annual_ctc=annual_ctc,
            net_take_home_monthly=target_net,
            effective_from=timezone.localdate(),
            is_active=True,
        )
        app.stage = "HIRED"
        app.status = "Onboarded"
        app.onboarded_employee = emp
        app.save()

    return Response({
        "success": True,
        "message": f"Candidate onboarded as {emp.employee_code}",
        "emp_code": emp.employee_code,
        "employee": serialize_employee(emp),
        "application": _serialize_app(app),
    }, status=201)
