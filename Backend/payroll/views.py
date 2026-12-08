import datetime
from calendar import monthrange
from decimal import Decimal
from django.db import transaction
from django.http import HttpResponse
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes, parser_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from config.parsers import RawBinaryParser
from config.permissions import IsAdmin, IsAdminOrHR, _role
from config.utils import iso_date, iso_dt, js_round, is_valid_uuid
from accounts.models import Employee
from workforce.models import LeaveRequest
from payroll.models import (
    PayrollComponent,
    SalaryStructure,
    SalaryStructureItem,
    PayrollLocationPolicy,
    PayrollLocationPolicyHistory,
    EmployeeSalaryAssignment,
    PayrollRun,
    SalarySlip,
    SalarySlipItem,
    PayrollAuditLog,
    PayrollImportStaging,
)
from payroll.services.calculation_engine import calculate_employee_slip
from payroll.services.ctc_reconciliation import decompose_from_net_salary, reconcile_from_annual_ctc
from payroll.services.bank_export import generate_bank_transfer_csv
from payroll.services.bulk_import import (
    build_template_bytes,
    parse_raw_upload,
    validate_and_stage,
    commit_staged_batch,
)
from payroll.services.payroll_pilot import compare_kredily_registers


def _serialize_policy(p: PayrollLocationPolicy):
    return {
        "id": str(p.id),
        "code": p.code,
        "name": p.name,
        "description": p.notes,
        "state_code": p.state_code,
        "city": p.city,
        "address": p.address,
        "is_active": p.is_active,
        "basic_calculation_mode": p.basic_calculation_mode,
        "basic_percent_of_net": float(p.basic_percent_of_net),
        "basic_fixed_amount": float(p.basic_fixed_amount),
        "da_fixed_amount": float(p.da_fixed_amount),
        "hra_percent_of_basic_da": float(p.hra_percent_of_basic_da),
        "washing_allowance": float(p.washing_allowance),
        "education_allowance": float(p.education_allowance),
        "conveyance_allowance": float(p.conveyance_allowance),
        "medical_allowance": float(p.medical_allowance),
        "books_periodicals": float(p.books_periodicals),
        "special_allowance_mode": p.special_allowance_mode,
        "pf_ceiling_mode": p.pf_ceiling_mode,
        "employee_pf_rate": float(p.employee_pf_rate),
        "employer_pf_rate": float(p.employer_pf_rate),
        "bonus_rate": float(p.bonus_rate),
        "gratuity_rate": float(p.gratuity_rate),
        "esic_applicable": p.esic_applicable,
        "esic_employee_rate": float(p.esic_employee_rate),
        "esic_employer_rate": float(p.esic_employer_rate),
        "esic_wage_limit": float(p.esic_wage_limit),
        "pt_applicable": p.pt_applicable,
        "pt_slabs_override_json": p.pt_slabs_override_json,
        "version": p.version,
        "updated_at": iso_dt(p.updated_at),
    }


def _num_to_indian_words(n: int) -> str:
    n = int(max(0, round(float(n or 0))))
    if n == 0:
        return "Rupees Zero Only"
    ones = [
        "", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
        "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
        "Seventeen", "Eighteen", "Nineteen",
    ]
    tens = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]

    def two_digits(x):
        if x < 20:
            return ones[x]
        return (tens[x // 10] + (" " + ones[x % 10] if x % 10 else "")).strip()

    def three_digits(x):
        if x < 100:
            return two_digits(x)
        rem = x % 100
        return (ones[x // 100] + " Hundred" + (" " + two_digits(rem) if rem else "")).strip()

    parts = []
    crore, n = divmod(n, 10000000)
    lakh, n = divmod(n, 100000)
    thousand, n = divmod(n, 1000)
    if crore:
        parts.append(two_digits(crore) + " Crore")
    if lakh:
        parts.append(two_digits(lakh) + " Lakh")
    if thousand:
        parts.append(two_digits(thousand) + " Thousand")
    if n:
        parts.append(three_digits(n))
    return "Rupees " + " ".join(parts) + " Only"


def _build_slip_items_lists(s: SalarySlip):
    raw_earnings = [
        ("BASIC", "Basic Salary", "Core fixed salary component", float(s.basic_pay or 0)),
        ("DA", "Dearness Allowance (DA)", "Fixed cost-of-living allowance", float(s.da_pay or 0)),
        ("HRA", "House Rent Allowance (HRA)", "Tax-exempt housing component", float(s.hra_pay or 0)),
        ("CONV", "Conveyance Allowance", "Commute reimbursement allowance", float(s.conveyance_pay or 0)),
        ("MED", "Medical Allowance", "Monthly health & medical allowance", float(s.medical_allowance or 0)),
        ("WASH", "Washing & Uniform Allowance", "Shop-floor uniform maintenance", float(s.washing_allowance or 0)),
        ("EDU", "Children Education Allowance", "Statutory education allowance", float(s.education_allowance or 0)),
        ("BOOKS", "Books & Periodicals", "Technical skill development", float(s.books_periodicals or 0)),
        ("SPECIAL", "Special / Balancing Allowance", "Reconciled residual earnings", float(s.special_allowance or 0)),
    ]
    earnings = [
        {"component_code": c, "component_name": name, "description": desc, "amount": amt}
        for c, name, desc, amt in raw_earnings
        if amt > 0
    ]

    raw_deductions = [
        ("EPF_EE", "Employees' Provident Fund (EPF)", "12% statutory PF contribution", float(s.epf_employee or 0)),
        ("VPF", "Voluntary Provident Fund (VPF)", "Additional voluntary PF deduction", float(s.vpf_employee or 0)),
        ("ESIC_EE", "ESIC Contribution (0.75%)", "Employees' State Insurance", float(s.esic_employee or 0)),
        ("PT", "Professional Tax (PT)", "State statutory slab deduction", float(s.professional_tax or 0)),
        ("TDS", "Income Tax (TDS)", "Monthly withheld income tax", float(s.tds_deduction or 0)),
    ]
    deductions = [
        {"component_code": c, "component_name": name, "description": desc, "amount": amt}
        for c, name, desc, amt in raw_deductions
        if amt > 0
    ]

    raw_employer = [
        ("EPF_ER", "Employer EPF Share", float(s.epf_employer or 0)),
        ("EPS_ER", "Employer EPS-95 Pension", float(s.eps_employer or 0)),
        ("ESIC_ER", "Employer ESIC (3.25%)", float(s.esic_employer or 0)),
        ("GRATUITY", "Gratuity Provision (4.81%)", float(s.gratuity_employer or 0)),
        ("BONUS", "Statutory Bonus Provision", float(s.bonus_pay or 0)),
    ]
    employer_contributions = [
        {"component_code": c, "component_name": name, "amount": amt}
        for c, name, amt in raw_employer
        if amt > 0
    ]
    return earnings, deductions, employer_contributions


def _serialize_slip(s: SalarySlip):
    emp = s.employee
    dept_name = emp.department.name if emp.department else None
    return {
        "id": str(s.id),
        "payroll_run_id": str(s.payroll_run_id),
        "run_code": s.payroll_run.run_code if s.payroll_run else None,
        "run_status": s.payroll_run.status if s.payroll_run else s.status,
        "employee_id": str(emp.employee_id),
        "employee_code": emp.employee_code,
        "employee_name": emp.full_name,
        "first_name": emp.first_name,
        "last_name": emp.last_name,
        "designation": emp.designation,
        "department": dept_name,
        "department_name": dept_name,
        "bank_name": emp.bank_name,
        "bank_account_number": emp.bank_account_number,
        "bank_account_no": emp.bank_account_number,
        "ifsc_code": emp.ifsc_code,
        "pan_number": emp.pan_number,
        "uan_number": emp.uan_number,
        "pf_number": emp.pf_number,
        "tax_regime": emp.tax_regime or "NEW",
        "slip_number": s.slip_number,
        "month": s.month,
        "year": s.year,
        "working_days_in_month": float(s.working_days_in_month),
        "total_working_days": float(s.working_days_in_month),
        "days_worked": float(s.days_worked),
        "paid_days": float(s.paid_days),
        "payment_days": float(s.paid_days),
        "lop_days": float(s.lop_days),
        "lwp_days": float(s.lop_days),
        "timesheet_hours": 0,
        "annual_ctc": float(s.annual_ctc),
        "monthly_ctc": float(s.monthly_ctc),
        "basic_pay": float(s.basic_pay),
        "da_pay": float(s.da_pay),
        "hra_pay": float(s.hra_pay),
        "conveyance_pay": float(s.conveyance_pay),
        "special_allowance": float(s.special_allowance),
        "washing_allowance": float(s.washing_allowance),
        "education_allowance": float(s.education_allowance),
        "medical_allowance": float(s.medical_allowance),
        "books_periodicals": float(s.books_periodicals),
        "bonus_pay": float(s.bonus_pay),
        "gross_pay": float(s.gross_earnings),
        "gross_earnings": float(s.gross_earnings),
        "epf_employee": float(s.epf_employee),
        "vpf_employee": float(s.vpf_employee),
        "esic_employee": float(s.esic_employee),
        "professional_tax": float(s.professional_tax),
        "tds_deduction": float(s.tds_deduction),
        "total_deductions": float(s.total_deductions),
        "net_pay": float(s.net_pay),
        "rounded_net_pay": int(s.rounded_net_pay),
        "net_pay_in_words": _num_to_indian_words(s.rounded_net_pay),
        "epf_employer": float(s.epf_employer),
        "eps_employer": float(s.eps_employer),
        "edli_employer": float(s.edli_employer),
        "epf_admin_charges": float(s.epf_admin_charges),
        "esic_employer": float(s.esic_employer),
        "gratuity_employer": float(s.gratuity_employer),
        "total_employer_contributions": float(s.total_employer_contributions),
        "calculation_mode": s.calculation_mode,
        "is_zero_variance_verified": s.is_zero_variance_verified,
        "policy_snapshot_json": s.policy_snapshot_json,
        "validation_warnings_json": s.validation_warnings_json,
        "status": s.status,
        "component_breakdown": {
            "basic": float(s.basic_pay),
            "da": float(s.da_pay),
            "hra": float(s.hra_pay),
            "conveyance": float(s.conveyance_pay),
            "specialAllowance": float(s.special_allowance),
            "employeePF": float(s.epf_employee),
            "vpf": float(s.vpf_employee),
            "employeeESIC": float(s.esic_employee),
            "professionalTax": float(s.professional_tax),
            "tds": float(s.tds_deduction),
        },
        "employer_contributions": {
            "employerPF": float(s.epf_employer) + float(s.eps_employer),
            "employerEPS": float(s.eps_employer),
            "employerEPF": float(s.epf_employer),
            "employerESIC": float(s.esic_employer),
            "employerGratuity": float(s.gratuity_employer),
        },
        "created_at": iso_dt(s.created_at),
    }


def _serialize_run(r: PayrollRun):
    return {
        "id": str(r.id),
        "runId": str(r.id),
        "run_code": r.run_code,
        "runCode": r.run_code,
        "month": r.month,
        "year": r.year,
        "pay_period_start": iso_date(r.pay_period_start),
        "pay_period_end": iso_date(r.pay_period_end),
        "status": r.status,
        "total_employees": r.total_employees,
        "total_gross_earnings": float(r.total_gross_earnings),
        "total_deductions": float(r.total_deductions),
        "total_employer_contributions": float(r.total_employer_contributions),
        "total_net_pay": float(r.total_net_pay),
        "totalNetPay": float(r.total_net_pay),
        "total_ctc": float(r.total_ctc),
        "total_pf_employee": float(r.total_pf_employee),
        "total_pf_employer": float(r.total_pf_employer),
        "total_esic_employee": float(r.total_esic_employee),
        "total_esic_employer": float(r.total_esic_employer),
        "total_pt": float(r.total_pt),
        "total_tds": float(r.total_tds),
        "prepared_by": r.prepared_by,
        "submitted_by": r.submitted_by,
        "submitted_at": iso_dt(r.submitted_at),
        "approved_by": r.approved_by,
        "approved_at": iso_dt(r.approved_at),
        "finalized_by": r.finalized_by,
        "finalized_at": iso_dt(r.finalized_at),
        "paid_at": iso_dt(r.paid_at),
        "payment_reference": r.payment_reference,
        "payment_mode": r.payment_mode,
        "approval_notes": r.approval_notes,
        "rejection_reason": r.rejection_reason,
        "created_at": iso_dt(r.created_at),
    }


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def payroll_components(request):
    rows = [
        {
            "id": str(c.id),
            "code": c.code,
            "name": c.name,
            "component_type": c.component_type,
            "calculation_type": c.calculation_type,
            "percentage_of": c.percentage_of,
            "percentage_value": float(c.percentage_value),
            "default_amount": float(c.default_amount),
            "is_taxable": c.is_taxable,
            "is_pf_wage": c.is_pf_wage,
            "is_esic_wage": c.is_esic_wage,
            "is_statutory": c.is_statutory,
            "is_active": c.is_active,
        }
        for c in PayrollComponent.objects.filter(is_active=True)
    ]
    return Response({"success": True, "data": rows})


@api_view(["GET", "POST"])
@permission_classes([IsAdminOrHR])
def payroll_structures(request):
    if request.method == "GET":
        rows = []
        for s in SalaryStructure.objects.prefetch_related("items__component").filter(is_active=True):
            rows.append({
                "id": str(s.id),
                "code": s.code,
                "name": s.name,
                "description": s.description,
                "is_active": s.is_active,
                "items": [
                    {
                        "id": str(it.id),
                        "component_code": it.component.code,
                        "component_name": it.component.name,
                        "component_type": it.component.component_type,
                        "calculation_type": it.calculation_type,
                        "value": float(it.value),
                    }
                    for it in s.items.all().order_by("display_order")
                ],
            })
        return Response({"success": True, "data": rows})

    d = request.data
    name = d.get("name")
    code = d.get("code") or f"STR-{SalaryStructure.objects.count() + 1:03d}"
    if not name:
        return Response({"error": "Structure name is required"}, status=400)
    s = SalaryStructure.objects.create(code=code, name=name, description=d.get("description") or "")
    for idx, it in enumerate(d.get("items") or [], start=1):
        comp = PayrollComponent.objects.filter(code=it.get("component_code")).first()
        if comp:
            SalaryStructureItem.objects.create(
                structure=s,
                component=comp,
                calculation_type=it.get("calculation_type") or comp.calculation_type,
                value=Decimal(str(it.get("value") or 0)),
                display_order=idx,
            )
    return Response({"success": True, "data": {"id": str(s.id), "code": s.code, "name": s.name}}, status=201)


@api_view(["GET", "POST"])
@permission_classes([IsAdminOrHR])
def payroll_assignments(request):
    if request.method == "GET":
        emps = Employee.objects.select_related("department", "location_policy").filter(is_active=True).order_by("employee_code")
        asg_map = {str(a.employee_id): a for a in EmployeeSalaryAssignment.objects.select_related("structure", "location_policy").filter(is_active=True)}
        rows = []
        for e in emps:
            a = asg_map.get(str(e.employee_id))
            rows.append({
                "employee_id": str(e.employee_id),
                "employee_code": e.employee_code,
                "employee_name": e.full_name,
                "email": e.email,
                "department": e.department.name if e.department else None,
                "designation": e.designation,
                "calculation_mode": a.calculation_mode if a else e.calculation_mode,
                "annual_ctc": float(a.annual_ctc) if a else 0,
                "net_take_home_monthly": float(a.net_take_home_monthly) if a else float(e.net_take_home_monthly or 0),
                "structure_id": str(a.structure_id) if (a and a.structure_id) else None,
                "structure_name": a.structure.name if (a and a.structure) else None,
                "location_policy_id": str(e.location_policy_id) if e.location_policy_id else (str(a.location_policy_id) if (a and a.location_policy_id) else None),
                "location_policy_name": e.location_policy.name if e.location_policy else (a.location_policy.name if (a and a.location_policy) else None),
                "pan_number": e.pan_number,
                "uan_number": e.uan_number,
                "bank_account_number": e.bank_account_number,
                "ifsc_code": e.ifsc_code,
                "bank_name": e.bank_name,
                "pf_applicable": e.pf_applicable,
                "esic_applicable": e.esic_applicable,
                "pt_applicable": e.pt_applicable,
                "tax_regime": e.tax_regime,
            })
        return Response({"success": True, "data": rows})

    d = request.data
    emp_id = d.get("employeeId") or d.get("employee_id")
    emp = Employee.objects.filter(employee_id=emp_id).first()
    if not emp:
        return Response({"error": "Employee not found"}, status=404)
    ann_ctc = Decimal(str(d.get("annualCtc") or d.get("annual_ctc") or 0))
    net_m = Decimal(str(d.get("netTakeHomeMonthly") or d.get("net_take_home_monthly") or 0))
    mode = d.get("calculationMode") or d.get("calculation_mode") or emp.calculation_mode
    pol_id = d.get("locationPolicyId") or d.get("location_policy_id")
    pol = PayrollLocationPolicy.objects.filter(id=pol_id).first() if is_valid_uuid(pol_id) else emp.location_policy
    str_id = d.get("structureId") or d.get("structure_id")
    struct = SalaryStructure.objects.filter(id=str_id).first() if is_valid_uuid(str_id) else None

    EmployeeSalaryAssignment.objects.filter(employee=emp, is_active=True).update(is_active=False)
    asg = EmployeeSalaryAssignment.objects.create(
        employee=emp,
        structure=struct,
        location_policy=pol,
        calculation_mode=mode,
        annual_ctc=ann_ctc,
        net_take_home_monthly=net_m,
        effective_from=d.get("effectiveFrom") or timezone.localdate(),
        is_active=True,
    )
    emp.calculation_mode = mode
    if net_m > 0:
        emp.net_take_home_monthly = net_m
    if pol:
        emp.location_policy = pol
    emp.save(update_fields=["calculation_mode", "net_take_home_monthly", "location_policy", "updated_at"])
    return Response({"success": True, "data": {"id": str(asg.id), "employee_id": str(emp.employee_id)}, "message": "Compensation assignment updated"}, status=201)


@api_view(["PUT"])
@permission_classes([IsAdminOrHR])
def update_employee_statutory_banking(request, employee_id):
    emp = Employee.objects.filter(employee_id=employee_id).first()
    if not emp:
        return Response({"error": "Employee not found"}, status=404)
    d = request.data
    for body_k, attr in [
        ("panNumber", "pan_number"),
        ("pan_number", "pan_number"),
        ("uanNumber", "uan_number"),
        ("uan_number", "uan_number"),
        ("pfNumber", "pf_number"),
        ("esicNumber", "esic_number"),
        ("bankAccountNumber", "bank_account_number"),
        ("bank_account_number", "bank_account_number"),
        ("ifscCode", "ifsc_code"),
        ("ifsc_code", "ifsc_code"),
        ("bankName", "bank_name"),
        ("bank_name", "bank_name"),
        ("bankBranch", "bank_branch"),
        ("workLocation", "work_location"),
        ("ptState", "pt_state"),
        ("taxRegime", "tax_regime"),
        ("pfCeilingMode", "pf_ceiling_mode"),
    ]:
        if body_k in d:
            setattr(emp, attr, d[body_k])
    for bool_k, attr in [
        ("pfApplicable", "pf_applicable"),
        ("esicApplicable", "esic_applicable"),
        ("ptApplicable", "pt_applicable"),
    ]:
        if bool_k in d:
            setattr(emp, attr, bool(d[bool_k]))
    if "vpfMonthlyAmount" in d:
        emp.vpf_monthly_amount = Decimal(str(d["vpfMonthlyAmount"] or 0))
    emp.save()
    return Response({"success": True, "message": "Statutory & banking profile updated"})


@api_view(["GET"])
@permission_classes([IsAdminOrHR])
def payroll_readiness(request):
    today = timezone.localdate()
    month = int(request.GET.get("month") or today.month)
    year = int(request.GET.get("year") or today.year)
    emps = list(Employee.objects.filter(is_active=True))
    asg_ids = set(EmployeeSalaryAssignment.objects.filter(is_active=True).values_list("employee_id", flat=True))
    warnings = []
    ready = 0
    for e in emps:
        has_comp = e.employee_id in asg_ids or float(e.net_take_home_monthly or 0) > 0
        if has_comp:
            ready += 1
        if not e.pan_number:
            warnings.append({"employeeCode": e.employee_code, "message": "Missing PAN number"})
        if not e.bank_account_number:
            warnings.append({"employeeCode": e.employee_code, "message": "Missing bank account"})
    return Response({
        "success": True,
        "data": {
            "month": month,
            "year": year,
            "readiness": {
                "isValid": ready > 0,
                "totalActiveEmployees": len(emps),
                "readyEmployees": ready,
                "blockedEmployees": len(emps) - ready,
                "warnings": warnings,
            },
        },
    })


@api_view(["POST"])
@permission_classes([IsAdminOrHR])
def create_draft_payroll_run(request):
    today = timezone.localdate()
    month = int(request.data.get("month") or today.month)
    year = int(request.data.get("year") or today.year)
    last_day = monthrange(year, month)[1]
    p_start = datetime.date(year, month, 1)
    p_end = datetime.date(year, month, last_day)
    run_code = f"PAY-{year}-{month:02d}"

    with transaction.atomic():
        PayrollRun.objects.filter(month=month, year=year, status="DRAFT").delete()
        existing_locked = PayrollRun.objects.filter(month=month, year=year).exclude(status="DRAFT").first()
        if existing_locked:
            run_code = f"PAY-{year}-{month:02d}-{timezone.now().strftime('%H%M%S')}"

        run = PayrollRun.objects.create(
            run_code=run_code,
            month=month,
            year=year,
            pay_period_start=p_start,
            pay_period_end=p_end,
            status="DRAFT",
            prepared_by=request.user.id,
        )

        emps = Employee.objects.select_related("department", "location_policy").filter(is_active=True).order_by("employee_code")
        asg_map = {
            str(a.employee_id): a
            for a in EmployeeSalaryAssignment.objects.select_related("location_policy").filter(is_active=True)
        }
        default_pol = PayrollLocationPolicy.objects.filter(is_active=True).first()

        tot_gross = tot_ded = tot_emplyr = tot_net = tot_ctc = 0
        tot_pf_ee = tot_pf_er = tot_esic_ee = tot_esic_er = tot_pt = tot_tds = 0
        cnt = 0

        for emp in emps:
            asg = asg_map.get(str(emp.employee_id))
            pol = emp.location_policy or (asg.location_policy if asg else None) or default_pol
            calc = calculate_employee_slip(emp, asg, pol, month, year)
            if not calc.get("isValid"):
                continue

            e_data = calc["earnings"]
            d_data = calc["deductions"]
            er_data = calc["employerCosts"]

            gross = calc["grossSalary"]
            ded = d_data["totalDeductions"]
            net = calc["netSalary"]
            er_tot = er_data["totalEmployerCosts"]
            m_ctc = calc["monthlyCtc"]
            a_ctc = calc["annualCtc"]

            slip = SalarySlip.objects.create(
                payroll_run=run,
                employee=emp,
                slip_number=f"SLIP/{year}/{month:02d}/{emp.employee_code}",
                month=month,
                year=year,
                working_days_in_month=calc["workingDays"],
                days_worked=calc["daysWorked"],
                paid_days=calc["paidDays"],
                lop_days=calc["lopDays"],
                annual_ctc=a_ctc,
                monthly_ctc=m_ctc,
                basic_pay=e_data.get("basic", 0),
                da_pay=e_data.get("da", 0),
                hra_pay=e_data.get("hra", 0),
                conveyance_pay=e_data.get("conveyanceAllowance", 0),
                special_allowance=e_data.get("specialAllowance", 0),
                washing_allowance=e_data.get("washingAllowance", 0),
                education_allowance=e_data.get("educationAllowance", 0),
                medical_allowance=e_data.get("medicalAllowance", 0),
                books_periodicals=e_data.get("booksPeriodicals", 0),
                bonus_pay=er_data.get("employerBonus", 0),
                gross_earnings=gross,
                epf_employee=d_data.get("employeePF", 0),
                vpf_employee=d_data.get("vpf", 0),
                esic_employee=d_data.get("employeeESIC", 0),
                professional_tax=d_data.get("professionalTax", 0),
                tds_deduction=d_data.get("tds", 0),
                total_deductions=ded,
                net_pay=net,
                rounded_net_pay=js_round(net),
                epf_employer=er_data.get("employerEPF", 0),
                eps_employer=er_data.get("employerEPS", 0),
                esic_employer=er_data.get("employerESIC", 0),
                gratuity_employer=er_data.get("employerGratuity", 0),
                total_employer_contributions=er_tot,
                calculation_mode=calc.get("mode", emp.calculation_mode),
                is_zero_variance_verified=(calc.get("reconciliationVariance", 0) == 0),
                policy_snapshot_json=calc.get("policySnapshot"),
                calculation_breakdown_json=calc,
                validation_warnings_json=calc.get("warnings") or [],
                status="DRAFT",
            )
            cnt += 1
            tot_gross += gross
            tot_ded += ded
            tot_emplyr += er_tot
            tot_net += net
            tot_ctc += m_ctc
            tot_pf_ee += d_data.get("employeePF", 0) + d_data.get("vpf", 0)
            tot_pf_er += er_data.get("employerPF", 0)
            tot_esic_ee += d_data.get("employeeESIC", 0)
            tot_esic_er += er_data.get("employerESIC", 0)
            tot_pt += d_data.get("professionalTax", 0)
            tot_tds += d_data.get("tds", 0)

        run.total_employees = cnt
        run.total_gross_earnings = tot_gross
        run.total_deductions = tot_ded
        run.total_employer_contributions = tot_emplyr
        run.total_net_pay = tot_net
        run.total_ctc = tot_ctc
        run.total_pf_employee = tot_pf_ee
        run.total_pf_employer = tot_pf_er
        run.total_esic_employee = tot_esic_ee
        run.total_esic_employer = tot_esic_er
        run.total_pt = tot_pt
        run.total_tds = tot_tds
        run.save()

        PayrollAuditLog.objects.create(
            payroll_run=run,
            action="CREATE_DRAFT",
            actor_id=request.user.id,
            actor_name=request.user.name,
            actor_role=_role(request),
            new_status="DRAFT",
        )

    return Response({"success": True, "data": _serialize_run(run), "message": f"Draft payroll run created with {cnt} slips"})


@api_view(["GET"])
@permission_classes([IsAdminOrHR])
def list_payroll_runs(request):
    runs = [_serialize_run(r) for r in PayrollRun.objects.all()]
    return Response({"success": True, "data": runs})


@api_view(["GET"])
@permission_classes([IsAdminOrHR])
def payroll_run_detail(request, pk):
    run = PayrollRun.objects.filter(id=pk).first()
    if not run:
        return Response({"error": "Payroll run not found"}, status=404)
    slips = SalarySlip.objects.select_related("employee__department", "payroll_run").filter(payroll_run=run).order_by(
        "employee__employee_code"
    )
    data = _serialize_run(run)
    data["slips"] = [_serialize_slip(s) for s in slips]
    return Response({"success": True, "data": data})


@api_view(["POST"])
@permission_classes([IsAdminOrHR])
def submit_payroll_run(request, pk):
    run = PayrollRun.objects.filter(id=pk).first()
    if not run:
        return Response({"error": "Payroll run not found"}, status=404)
    if run.status != "DRAFT":
        return Response({"error": f"Cannot submit run in {run.status} state"}, status=400)
    run.status = "SUBMITTED"
    run.submitted_by = request.user.id
    run.submitted_at = timezone.now()
    run.save()
    run.slips.update(status="SUBMITTED")
    return Response({"success": True, "data": _serialize_run(run), "message": "Payroll run submitted for approval"})


@api_view(["POST"])
@permission_classes([IsAdminOrHR])
def approve_payroll_run(request, pk):
    run = PayrollRun.objects.filter(id=pk).first()
    if not run:
        return Response({"error": "Payroll run not found"}, status=404)
    if run.status != "SUBMITTED":
        return Response({"error": f"Run must be SUBMITTED before approval (currently {run.status})"}, status=400)

    # Maker-Checker guard: submitter cannot approve own run unless ADMIN
    if (
        _role(request) != "ADMIN"
        and run.submitted_by
        and run.submitted_by.lower().strip() == request.user.id.lower().strip()
    ):
        return Response(
            {"error": "Maker-Checker violation: You cannot approve a payroll run that you submitted."},
            status=403,
        )

    run.status = "APPROVED"
    run.approved_by = request.user.id
    run.approved_at = timezone.now()
    run.approval_notes = request.data.get("approvalNotes") or request.data.get("notes") or "Approved"
    run.save()
    run.slips.update(status="APPROVED")
    return Response({"success": True, "data": _serialize_run(run), "message": "Payroll run approved"})


@api_view(["POST"])
@permission_classes([IsAdminOrHR])
def reject_payroll_run(request, pk):
    run = PayrollRun.objects.filter(id=pk).first()
    if not run:
        return Response({"error": "Payroll run not found"}, status=404)
    reason = request.data.get("rejectionReason") or request.data.get("reason") or ""
    if not reason.strip():
        return Response({"error": "Rejection reason is required"}, status=400)
    run.status = "DRAFT"
    run.rejection_reason = reason.strip()
    run.save()
    run.slips.update(status="DRAFT")
    return Response({"success": True, "data": _serialize_run(run), "message": "Payroll run returned to DRAFT"})


@api_view(["POST"])
@permission_classes([IsAdminOrHR])
def finalize_payroll_run(request, pk):
    run = PayrollRun.objects.filter(id=pk).first()
    if not run:
        return Response({"error": "Payroll run not found"}, status=404)
    if run.status != "APPROVED":
        return Response({"error": "Run must be APPROVED before finalizing"}, status=400)
    run.status = "FINALIZED"
    run.finalized_by = request.user.id
    run.finalized_at = timezone.now()
    run.save()
    run.slips.update(status="FINALIZED")
    return Response({"success": True, "data": _serialize_run(run), "message": "Payroll run finalized & locked"})


@api_view(["POST"])
@permission_classes([IsAdminOrHR])
def record_payroll_payment(request, pk):
    run = PayrollRun.objects.filter(id=pk).first()
    if not run:
        return Response({"error": "Payroll run not found"}, status=404)
    run.status = "PAID"
    run.paid_at = timezone.now()
    run.payment_reference = request.data.get("paymentReference") or request.data.get("reference") or f"UTR-{timezone.now().strftime('%Y%m%d%H%M')}"
    run.payment_mode = request.data.get("paymentMode") or "NEFT/RTGS"
    run.save()
    run.slips.update(status="PAID")
    return Response({"success": True, "data": _serialize_run(run), "message": "Payment recorded"})


@api_view(["GET"])
@permission_classes([IsAdminOrHR])
def bank_export_csv(request, pk):
    run = PayrollRun.objects.filter(id=pk).first()
    if not run:
        return Response({"error": "Payroll run not found"}, status=404)
    csv_text = generate_bank_transfer_csv(run)
    resp = HttpResponse(csv_text, content_type="text/csv")
    resp["Content-Disposition"] = f'attachment; filename="NEFT_Bank_Advice_{run.run_code}.csv"'
    return resp


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_salary_slips(request):
    slips = (
        SalarySlip.objects.select_related("employee__department", "payroll_run")
        .filter(employee_id=request.user.id, payroll_run__status__in=["FINALIZED", "PAID"])
        .order_by("-year", "-month")
    )
    return Response({"success": True, "data": [_serialize_slip(s) for s in slips]})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def salary_slip_detail(request, pk):
    slip = SalarySlip.objects.select_related("employee__department", "payroll_run").filter(id=pk).first()
    if not slip:
        return Response({"error": "Salary slip not found"}, status=404)
    if _role(request) not in ("ADMIN", "HR") and str(slip.employee_id) != request.user.id:
        return Response({"error": "Forbidden: You cannot view another employee's salary slip"}, status=403)
    slip_dict = _serialize_slip(slip)
    earnings, deductions, employer_contributions = _build_slip_items_lists(slip)
    return Response({
        "success": True,
        "data": {
            "slip": slip_dict,
            "earnings": earnings,
            "deductions": deductions,
            "employerContributions": employer_contributions,
            **slip_dict,
        },
    })


@api_view(["GET"])
@permission_classes([IsAdminOrHR])
def statutory_reports(request):
    today = timezone.localdate()
    month = int(request.GET.get("month") or today.month)
    year = int(request.GET.get("year") or today.year)
    slips = SalarySlip.objects.select_related("employee").filter(month=month, year=year)
    return Response({
        "success": True,
        "data": {
            "month": month,
            "year": year,
            "epfSummary": {
                "employeeShare": float(sum(s.epf_employee + s.vpf_employee for s in slips)),
                "employerEPF": float(sum(s.epf_employer for s in slips)),
                "employerEPS": float(sum(s.eps_employer for s in slips)),
                "totalRemittance": float(sum(s.epf_employee + s.vpf_employee + s.epf_employer + s.eps_employer for s in slips)),
            },
            "esicSummary": {
                "employeeShare": float(sum(s.esic_employee for s in slips)),
                "employerShare": float(sum(s.esic_employer for s in slips)),
                "totalRemittance": float(sum(s.esic_employee + s.esic_employer for s in slips)),
            },
            "ptSummary": {
                "totalPayable": float(sum(s.professional_tax for s in slips)),
                "employeeCount": sum(1 for s in slips if s.professional_tax > 0),
            },
            "tdsSummary": {
                "totalDeducted": float(sum(s.tds_deduction for s in slips)),
            },
            "slips": [_serialize_slip(s) for s in slips],
        },
    })


@api_view(["POST"])
@permission_classes([IsAdminOrHR])
def calculate_ctc_breakup(request):
    d = request.data
    res = reconcile_from_annual_ctc(
        annual_ctc=d.get("annualCtc") or d.get("annual_ctc") or 600000,
        policy=d.get("policy") or {},
        month=int(d.get("month") or 4),
        gender=d.get("gender") or "Male",
        tax_regime=d.get("taxRegime") or "NEW",
    )
    return Response({"success": True, "data": res})


@api_view(["POST"])
@permission_classes([IsAdminOrHR])
def reconcile_ctc_api(request):
    d = request.data
    mode = (d.get("mode") or d.get("calculationMode") or "NET_TO_CTC").upper()
    if "NET_TO_CTC" in mode or mode == "MODE_A_NET_TO_CTC":
        res = decompose_from_net_salary(
            net_salary=d.get("netSalary") or d.get("targetNet") or 26000,
            policy=d.get("policy") or {},
            month=int(d.get("month") or 4),
            gender=d.get("gender") or "Male",
            use_gross_for_pt=bool(d.get("useGrossForPt", True)),
        )
    else:
        res = reconcile_from_annual_ctc(
            annual_ctc=d.get("annualCtc") or 600000,
            policy=d.get("policy") or {},
            month=int(d.get("month") or 4),
            gender=d.get("gender") or "Male",
        )
    return Response({"success": True, "data": res})


@api_view(["POST"])
@permission_classes([IsAdminOrHR])
def simulate_location_policy(request):
    d = request.data
    mode = (d.get("mode") or "NET_TO_CTC").upper()
    pol = d.get("policy") or {}
    if "NET_TO_CTC" in mode:
        res = decompose_from_net_salary(
            net_salary=d.get("netSalary") or 26000,
            policy=pol,
            month=int(d.get("month") or 4),
            gender=d.get("gender") or "Male",
            use_gross_for_pt=bool(d.get("useGrossForPt", True)),
        )
    else:
        res = reconcile_from_annual_ctc(
            annual_ctc=d.get("annualCtc") or 450000,
            policy=pol,
            month=int(d.get("month") or 4),
            gender=d.get("gender") or "Male",
        )
    return Response({"success": True, "data": res})


@api_view(["POST"])
@permission_classes([IsAdminOrHR])
def pilot_kredily_compare(request):
    d = request.data
    patil_records = d.get("patilOneRecords") or []
    kredily_records = d.get("kredilyRecords") or []
    res = compare_kredily_registers(patil_records, kredily_records)
    return Response({"success": True, "data": res})


# ============================================================
# LOCATION POLICIES
# ============================================================
@api_view(["GET", "POST"])
@permission_classes([IsAdminOrHR])
def location_policies_list_create(request):
    if request.method == "GET":
        qs = PayrollLocationPolicy.objects.all().order_by("code")
        if request.GET.get("includeInactive") != "true":
            qs = qs.filter(is_active=True)
        rows = [_serialize_policy(p) for p in qs]
        return Response({"success": True, "policies": rows, "data": rows})

    d = request.data
    code = (d.get("code") or "").strip().upper()
    name = (d.get("name") or "").strip()
    if not code or not name:
        return Response({"error": "Policy name and unique code are required"}, status=400)
    if PayrollLocationPolicy.objects.filter(code__iexact=code).exists():
        return Response({"error": f"Location policy code {code} already exists"}, status=409)

    p = PayrollLocationPolicy.objects.create(
        code=code,
        name=name,
        notes=d.get("description") or d.get("notes") or "",
        state_code=d.get("state_code") or "MH",
        city=d.get("city") or "Pune",
        basic_calculation_mode=d.get("basic_calculation_mode") or "PERCENT_OF_NET",
        basic_percent_of_net=Decimal(str(d.get("basic_percent_of_net", 50))),
        basic_fixed_amount=Decimal(str(d.get("basic_fixed_amount", 0))),
        da_fixed_amount=Decimal(str(d.get("da_fixed_amount", 0))),
        hra_percent_of_basic_da=Decimal(str(d.get("hra_percent_of_basic_da", 5))),
        washing_allowance=Decimal(str(d.get("washing_allowance", 0))),
        education_allowance=Decimal(str(d.get("education_allowance", 0))),
        conveyance_allowance=Decimal(str(d.get("conveyance_allowance", 0))),
        medical_allowance=Decimal(str(d.get("medical_allowance", 0))),
        books_periodicals=Decimal(str(d.get("books_periodicals", 0))),
        pf_ceiling_mode=str(d.get("pf_ceiling_mode") or "15000"),
        employee_pf_rate=Decimal(str(d.get("employee_pf_rate", 0.12))),
        employer_pf_rate=Decimal(str(d.get("employer_pf_rate", 0.13))),
        bonus_rate=Decimal(str(d.get("bonus_rate", 0.0833))),
        gratuity_rate=Decimal(str(d.get("gratuity_rate", 0.0481))),
        esic_applicable=bool(d.get("esic_applicable", True)),
        esic_employee_rate=Decimal(str(d.get("esic_employee_rate", 0.0075))),
        esic_employer_rate=Decimal(str(d.get("esic_employer_rate", 0.0325))),
        pt_applicable=bool(d.get("pt_applicable", True)),
        pt_slabs_override_json=d.get("pt_slabs_override_json"),
        updated_by=request.user.id,
    )
    PayrollLocationPolicyHistory.objects.create(
        policy=p, version=1, snapshot_json=_serialize_policy(p), changed_by=request.user.name, change_reason="Initial creation"
    )
    return Response({"success": True, "data": _serialize_policy(p)}, status=201)


@api_view(["GET", "PUT", "DELETE"])
@permission_classes([IsAdminOrHR])
def location_policy_detail(request, pk):
    p = PayrollLocationPolicy.objects.filter(id=pk).first()
    if not p:
        return Response({"error": "Location policy not found"}, status=404)

    if request.method == "GET":
        return Response({"success": True, "data": _serialize_policy(p)})

    if request.method == "DELETE":
        p.is_active = False
        p.save(update_fields=["is_active", "updated_at"])
        return Response({"success": True, "message": "Policy deactivated"})

    d = request.data
    for f_dec in [
        "basic_percent_of_net", "basic_fixed_amount", "da_fixed_amount", "hra_percent_of_basic_da",
        "washing_allowance", "education_allowance", "conveyance_allowance", "medical_allowance",
        "books_periodicals", "employee_pf_rate", "employer_pf_rate", "bonus_rate", "gratuity_rate",
        "esic_employee_rate", "esic_employer_rate",
    ]:
        if f_dec in d:
            setattr(p, f_dec, Decimal(str(d[f_dec] or 0)))
    for f_str in ["name", "state_code", "city", "basic_calculation_mode", "pf_ceiling_mode"]:
        if f_str in d:
            setattr(p, f_str, d[f_str])
    if "description" in d:
        p.notes = d["description"]
    if "pt_slabs_override_json" in d:
        p.pt_slabs_override_json = d["pt_slabs_override_json"]
    if "esic_applicable" in d:
        p.esic_applicable = bool(d["esic_applicable"])
    if "pt_applicable" in d:
        p.pt_applicable = bool(d["pt_applicable"])
    p.version = int(p.version or 1) + 1
    p.updated_by = request.user.id
    p.save()

    PayrollLocationPolicyHistory.objects.create(
        policy=p,
        version=p.version,
        snapshot_json=_serialize_policy(p),
        changed_by=request.user.name,
        change_reason=d.get("changeReason") or f"Updated to v{p.version}",
    )
    return Response({"success": True, "data": _serialize_policy(p)})


@api_view(["GET"])
@permission_classes([IsAdminOrHR])
def location_policy_history(request, pk):
    rows = [
        {
            "id": str(h.id),
            "version": h.version,
            "snapshot_json": h.snapshot_json,
            "changed_by": h.changed_by,
            "change_reason": h.change_reason,
            "created_at": iso_dt(h.created_at),
        }
        for h in PayrollLocationPolicyHistory.objects.filter(policy_id=pk)
    ]
    return Response({"success": True, "data": rows})


@api_view(["POST"])
@permission_classes([IsAdminOrHR])
def location_policy_assign_employees(request, pk):
    p = PayrollLocationPolicy.objects.filter(id=pk).first()
    if not p:
        return Response({"error": "Location policy not found"}, status=404)
    emp_ids = request.data.get("employeeIds") or []
    updated = Employee.objects.filter(employee_id__in=emp_ids).update(location_policy=p)
    EmployeeSalaryAssignment.objects.filter(employee_id__in=emp_ids, is_active=True).update(location_policy=p)
    return Response({"success": True, "updated": updated, "message": f"Assigned policy to {updated} employees"})


# ============================================================
# BULK IMPORT
# ============================================================
@api_view(["GET"])
@permission_classes([IsAdminOrHR])
def bulk_import_template(request):
    content = build_template_bytes()
    resp = HttpResponse(content, content_type="text/csv")
    resp["Content-Disposition"] = 'attachment; filename="payroll_bulk_import_template.csv"'
    return resp


@api_view(["POST"])
@permission_classes([IsAdminOrHR])
@parser_classes([RawBinaryParser])
def bulk_import_preview(request):
    raw_bytes = request.body or b""
    rows = parse_raw_upload(raw_bytes, request.content_type)
    if not rows:
        return Response({"error": "No valid rows found in uploaded file"}, status=400)
    res = validate_and_stage(rows, uploaded_by=request.user.id, persist=True)
    return Response(res)


@api_view(["POST"])
@permission_classes([IsAdminOrHR])
@parser_classes([RawBinaryParser])
def bulk_import_execute(request):
    force = str(request.GET.get("force", "false")).lower() == "true"
    raw_bytes = request.body or b""
    rows = parse_raw_upload(raw_bytes, request.content_type)
    if not rows:
        return Response({"error": "Uploaded file contains no rows"}, status=400)
    staged = validate_and_stage(rows, uploaded_by=request.user.id, persist=True)
    commit_res = commit_staged_batch(staged["batchId"], force=force)
    return Response({
        "success": True,
        "message": f"Successfully imported {commit_res['imported']} employees (skipped {commit_res['skipped']}).",
        **commit_res,
    })


@api_view(["GET"])
@permission_classes([IsAdminOrHR])
def bulk_import_staging_list(request):
    qs = PayrollImportStaging.objects.all().order_by("-created_at", "row_number")
    batch_id = request.GET.get("batchId")
    if batch_id:
        qs = qs.filter(batch_id=batch_id)
    rows = [
        {
            "id": str(s.id),
            "batch_id": s.batch_id,
            "file_name": s.file_name,
            "row_number": s.row_number,
            "employee_code": (s.mapped_data_json or {}).get("employee_code"),
            "first_name": (s.mapped_data_json or {}).get("first_name"),
            "last_name": (s.mapped_data_json or {}).get("last_name"),
            "pan_number": (s.mapped_data_json or {}).get("pan_number"),
            "validation_status": s.validation_status,
            "validation_messages": s.validation_messages_json,
            "import_status": s.import_status,
            "created_at": iso_dt(s.created_at),
        }
        for s in qs[:500]
    ]
    return Response({"success": True, "data": rows, "total": qs.count()})
