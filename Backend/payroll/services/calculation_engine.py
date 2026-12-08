from calendar import monthrange
from config.utils import js_round
from payroll.services.ctc_reconciliation import (
    decompose_from_net_salary,
    reconcile_from_annual_ctc,
)


def calculate_employee_slip(
    emp,
    assignment,
    policy,
    month: int,
    year: int,
    lop_days: float = 0.0,
    ytd_tax_paid: float = 0.0,
):
    days_in_month = monthrange(year, month)[1]
    paid_days = max(0.0, float(days_in_month) - float(lop_days or 0))

    # Mid-month joiner proration
    if emp.joining_date and emp.joining_date.year == year and emp.joining_date.month == month:
        active_days = max(0, days_in_month - emp.joining_date.day + 1)
        paid_days = min(paid_days, float(active_days))

    # Mid-month exit proration
    if emp.date_of_exit and emp.date_of_exit.year == year and emp.date_of_exit.month == month:
        exit_days = min(days_in_month, emp.date_of_exit.day)
        paid_days = min(paid_days, float(exit_days))

    proration = paid_days / float(days_in_month) if days_in_month > 0 else 1.0

    calc_mode = (
        (assignment.calculation_mode if assignment else None)
        or emp.calculation_mode
        or "MODE_B_CTC_TO_NET"
    )
    pol_dict = {}
    if policy:
        pol_dict = {
            "id": str(policy.id),
            "code": policy.code,
            "name": policy.name,
            "version": policy.version,
            "state_code": policy.state_code,
            "basic_calculation_mode": policy.basic_calculation_mode,
            "basic_percent_of_net": float(policy.basic_percent_of_net),
            "basic_fixed_amount": float(policy.basic_fixed_amount),
            "da_fixed_amount": float(policy.da_fixed_amount),
            "hra_percent_of_basic_da": float(policy.hra_percent_of_basic_da),
            "washing_allowance": float(policy.washing_allowance),
            "education_allowance": float(policy.education_allowance),
            "conveyance_allowance": float(policy.conveyance_allowance),
            "medical_allowance": float(policy.medical_allowance),
            "books_periodicals": float(policy.books_periodicals),
            "pf_ceiling_mode": policy.pf_ceiling_mode,
            "employee_pf_rate": float(policy.employee_pf_rate),
            "employer_pf_rate": float(policy.employer_pf_rate),
            "bonus_rate": float(policy.bonus_rate),
            "gratuity_rate": float(policy.gratuity_rate),
            "esic_applicable": policy.esic_applicable,
            "esic_employee_rate": float(policy.esic_employee_rate),
            "esic_employer_rate": float(policy.esic_employer_rate),
            "esic_wage_limit": float(policy.esic_wage_limit),
            "pt_applicable": policy.pt_applicable,
            "pt_slabs_override_json": policy.pt_slabs_override_json,
        }

    if calc_mode == "MODE_A_NET_TO_CTC":
        base_net = float(
            (assignment.net_take_home_monthly if assignment and assignment.net_take_home_monthly else emp.net_take_home_monthly)
            or 26000
        )
        prorated_net = js_round(base_net * proration)
        res = decompose_from_net_salary(
            net_salary=prorated_net,
            policy=pol_dict,
            month=month,
            gender=emp.gender or "Male",
            pf_applicable=emp.pf_applicable,
            esic_applicable=emp.esic_applicable,
            pt_applicable=emp.pt_applicable,
            vpf_amount=float(emp.vpf_monthly_amount or 0),
        )
    else:
        ann_ctc = float((assignment.annual_ctc if assignment and assignment.annual_ctc else 600000))
        prorated_ctc = ann_ctc * proration
        res = reconcile_from_annual_ctc(
            annual_ctc=prorated_ctc,
            policy=pol_dict,
            month=month,
            gender=emp.gender or "Male",
            pf_applicable=emp.pf_applicable,
            esic_applicable=emp.esic_applicable,
            pt_applicable=emp.pt_applicable,
            tax_regime=emp.tax_regime or "NEW",
            vpf_amount=float(emp.vpf_monthly_amount or 0),
            ytd_tax_paid=ytd_tax_paid,
        )

    warnings = list(res.get("validations") or [])
    if not emp.pan_number:
        warnings.append({"tier": "WARNING", "code": "MISSING_PAN", "message": "PAN number missing"})
    if not emp.bank_account_number or not emp.ifsc_code:
        warnings.append({"tier": "WARNING", "code": "MISSING_BANK", "message": "Bank account / IFSC incomplete"})

    return {
        **res,
        "workingDays": days_in_month,
        "daysWorked": paid_days,
        "paidDays": paid_days,
        "lopDays": float(lop_days or 0),
        "policySnapshot": pol_dict,
        "warnings": warnings,
    }
