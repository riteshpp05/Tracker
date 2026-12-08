from config.utils import js_round
from payroll.services.statutory_rules import (
    calculate_epf,
    calculate_esic,
    calculate_professional_tax,
    calculate_tds,
)


def _policy_get(policy, key, default=0):
    if isinstance(policy, dict):
        return policy.get(key, default) if policy.get(key) is not None else default
    val = getattr(policy, key, default)
    return val if val is not None else default


def decompose_from_net_salary(
    net_salary,
    policy=None,
    month=4,
    gender="Male",
    use_gross_for_pt=True,
    esic_applicable=None,
    pt_applicable=None,
    pf_applicable=True,
    vpf_amount=0,
):
    policy = policy or {}
    target_net = js_round(float(net_salary or 0))
    validations = []

    basic_mode = str(_policy_get(policy, "basic_calculation_mode", "PERCENT_OF_NET")).upper()
    if basic_mode == "FIXED":
        basic = js_round(float(_policy_get(policy, "basic_fixed_amount", 0)))
    else:
        pct = float(_policy_get(policy, "basic_percent_of_net", 50))
        basic = js_round(target_net * (pct / 100.0))

    da = js_round(float(_policy_get(policy, "da_fixed_amount", 0)))
    hra_pct = float(_policy_get(policy, "hra_percent_of_basic_da", 5))
    hra = js_round((basic + da) * (hra_pct / 100.0))

    washing = js_round(float(_policy_get(policy, "washing_allowance", 0)))
    education = js_round(float(_policy_get(policy, "education_allowance", 0)))
    conveyance = js_round(float(_policy_get(policy, "conveyance_allowance", 0)))
    medical = js_round(float(_policy_get(policy, "medical_allowance", 0)))
    books = js_round(float(_policy_get(policy, "books_periodicals", 0)))

    fixed_sum = washing + education + conveyance + medical + books
    base_and_fixed = basic + da + hra + fixed_sum

    if base_and_fixed > target_net:
        validations.append({
            "tier": "ERROR",
            "code": "NET_TOO_LOW",
            "message": f"Target Net (₹{target_net}) is below minimum fixed Policy components (₹{base_and_fixed}).",
        })
        return {
            "isValid": False,
            "validations": validations,
            "netSalary": target_net,
            "grossSalary": 0,
            "monthlyCtc": 0,
            "annualCtc": 0,
            "earnings": {},
            "deductions": {},
            "employerCosts": {},
        }

    special_allowance = max(0, target_net - base_and_fixed)

    # Employee & Employer PF from policy
    pf_ceiling_mode = str(_policy_get(policy, "pf_ceiling_mode", "15000"))
    emp_pf_rate = float(_policy_get(policy, "employee_pf_rate", 0.12))
    emplyr_pf_rate = float(_policy_get(policy, "employer_pf_rate", 0.13))
    epf = calculate_epf(
        basic + da,
        ceiling_mode=pf_ceiling_mode,
        vpf_amount=vpf_amount,
        employee_rate=emp_pf_rate,
        employer_rate=emplyr_pf_rate,
        pf_applicable=pf_applicable,
    )
    emp_pf = epf["employeePF"] + epf["vpf"]
    if epf.get("complianceFlag"):
        validations.append({"tier": "WARNING", "code": "PF_25K_COMPLIANCE", "message": epf["complianceFlag"]})

    state_code = _policy_get(policy, "state_code", "MH")
    pt_flag = bool(_policy_get(policy, "pt_applicable", True)) if pt_applicable is None else bool(pt_applicable)
    custom_pt = _policy_get(policy, "pt_slabs_override_json", None)

    # Pass 1: PT on target net (or base)
    pt_pass1 = calculate_professional_tax(
        target_net, state=state_code, month=month, gender=gender, pt_applicable=pt_flag, custom_slabs=custom_pt
    )
    provisional_gross = target_net + emp_pf + pt_pass1

    # Pass 2 convergence: evaluate PT on full provisional gross
    if use_gross_for_pt:
        pt_final = calculate_professional_tax(
            provisional_gross, state=state_code, month=month, gender=gender, pt_applicable=pt_flag, custom_slabs=custom_pt
        )
    else:
        pt_final = pt_pass1

    esic_flag = bool(_policy_get(policy, "esic_applicable", True)) if esic_applicable is None else bool(esic_applicable)
    esic_limit = float(_policy_get(policy, "esic_wage_limit", 21000))
    esic_emp_rate = float(_policy_get(policy, "esic_employee_rate", 0.0075))
    esic_emplyr_rate = float(_policy_get(policy, "esic_employer_rate", 0.0325))

    esic_est = calculate_esic(
        target_net + emp_pf + pt_final,
        esic_applicable=esic_flag,
        wage_limit=esic_limit,
        emp_rate=esic_emp_rate,
        employer_rate=esic_emplyr_rate,
    )
    gross_salary = target_net + emp_pf + pt_final + esic_est["employeeESIC"]

    # Adjust special_allowance in Gross breakdown so Earnings sum == grossSalary
    special_in_gross = gross_salary - (basic + da + hra + fixed_sum)
    total_deductions = emp_pf + pt_final + esic_est["employeeESIC"]

    # Employer costs
    employer_pf = js_round(epf["pfWage"] * emplyr_pf_rate)
    bonus_rate = float(_policy_get(policy, "bonus_rate", 0.0833))
    gratuity_rate = float(_policy_get(policy, "gratuity_rate", 0.0481))
    employer_bonus = js_round((basic + da) * bonus_rate)
    employer_gratuity = js_round((basic + da) * gratuity_rate)
    employer_esic = esic_est["employerESIC"]

    total_employer_costs = employer_pf + employer_bonus + employer_gratuity + employer_esic
    monthly_ctc = gross_salary + total_employer_costs
    annual_ctc = monthly_ctc * 12

    return {
        "isValid": True,
        "mode": "MODE_A_NET_TO_CTC",
        "validations": validations,
        "netSalary": target_net,
        "grossSalary": gross_salary,
        "monthlyCtc": monthly_ctc,
        "annualCtc": annual_ctc,
        "reconciliationVariance": (gross_salary + total_employer_costs) - monthly_ctc,
        "earnings": {
            "basic": basic,
            "da": da,
            "basicPlusDA": basic + da,
            "hra": hra,
            "washingAllowance": washing,
            "educationAllowance": education,
            "conveyanceAllowance": conveyance,
            "medicalAllowance": medical,
            "booksPeriodicals": books,
            "fixedAllowances": fixed_sum,
            "specialAllowance": special_in_gross,
            "otherAllowance": special_in_gross,
            "grossSalary": gross_salary,
        },
        "deductions": {
            "employeePF": epf["employeePF"],
            "vpf": epf["vpf"],
            "professionalTax": pt_final,
            "employeeESIC": esic_est["employeeESIC"],
            "tds": 0,
            "totalDeductions": total_deductions,
        },
        "employerCosts": {
            "employerPF": employer_pf,
            "employerEPS": epf["employerEPS"],
            "employerEPF": max(0, employer_pf - epf["employerEPS"]),
            "employerBonus": employer_bonus,
            "employerGratuity": employer_gratuity,
            "employerESIC": employer_esic,
            "totalEmployerCosts": total_employer_costs,
        },
    }


def reconcile_from_annual_ctc(
    annual_ctc,
    policy=None,
    month=4,
    gender="Male",
    pf_applicable=True,
    esic_applicable=True,
    pt_applicable=True,
    tax_regime="NEW",
    vpf_amount=0,
    ytd_tax_paid=0,
):
    policy = policy or {}
    ann_ctc = float(annual_ctc or 0)
    monthly_ctc = js_round(ann_ctc / 12.0)

    emplyr_pf_rate = float(_policy_get(policy, "employer_pf_rate", 0.13))
    emp_pf_rate = float(_policy_get(policy, "employee_pf_rate", 0.12))
    gratuity_rate = float(_policy_get(policy, "gratuity_rate", 0.0481))
    pf_ceiling_mode = str(_policy_get(policy, "pf_ceiling_mode", "15000"))
    state_code = _policy_get(policy, "state_code", "Maharashtra")
    custom_pt = _policy_get(policy, "pt_slabs_override_json", None)

    # First estimate monthly basic at 40-50% of CTC to determine capped/uncapped employer costs
    basic_pct = float(_policy_get(policy, "basic_percent_of_net", 45))
    basic = js_round(monthly_ctc * (basic_pct / 100.0))
    da = js_round(float(_policy_get(policy, "da_fixed_amount", 0)))

    epf = calculate_epf(
        basic + da,
        ceiling_mode=pf_ceiling_mode,
        vpf_amount=vpf_amount,
        employee_rate=emp_pf_rate,
        employer_rate=emplyr_pf_rate,
        pf_applicable=pf_applicable,
    )
    employer_pf = js_round(epf["pfWage"] * emplyr_pf_rate) if pf_applicable else 0
    employer_gratuity = js_round((basic + da) * gratuity_rate)

    esic_est_gross = max(0, monthly_ctc - employer_pf - employer_gratuity)
    esic = calculate_esic(
        esic_est_gross,
        esic_applicable=esic_applicable,
        wage_limit=float(_policy_get(policy, "esic_wage_limit", 21000)),
    )
    employer_esic = esic["employerESIC"]
    total_employer = employer_pf + employer_gratuity + employer_esic
    gross_salary = max(0, monthly_ctc - total_employer)

    hra_pct = float(_policy_get(policy, "hra_percent_of_basic_da", 40))
    hra = js_round((basic + da) * (hra_pct / 100.0))
    conveyance = js_round(float(_policy_get(policy, "conveyance_allowance", 1600)))
    medical = js_round(float(_policy_get(policy, "medical_allowance", 1250)))
    washing = js_round(float(_policy_get(policy, "washing_allowance", 0)))
    education = js_round(float(_policy_get(policy, "education_allowance", 0)))
    books = js_round(float(_policy_get(policy, "books_periodicals", 0)))

    fixed_components = basic + da + hra + conveyance + medical + washing + education + books
    if fixed_components > gross_salary:
        # Scale proportionally if low CTC
        scale = gross_salary / max(1, fixed_components)
        basic = js_round(basic * scale)
        da = js_round(da * scale)
        hra = js_round(hra * scale)
        conveyance = js_round(conveyance * scale)
        medical = js_round(medical * scale)
        washing = 0
        education = 0
        books = 0
        special = max(0, gross_salary - (basic + da + hra + conveyance + medical))
    else:
        special = gross_salary - fixed_components

    pt = calculate_professional_tax(
        gross_salary, state=state_code, month=month, gender=gender, pt_applicable=pt_applicable, custom_slabs=custom_pt
    )
    tds_res = calculate_tds(
        gross_salary * 12,
        regime=tax_regime,
        month=month,
        ytd_tax_paid=ytd_tax_paid,
    )
    total_deductions = epf["employeePF"] + epf["vpf"] + esic["employeeESIC"] + pt + tds_res["monthlyTds"]
    net_salary = max(0, gross_salary - total_deductions)

    return {
        "isValid": True,
        "mode": "MODE_B_CTC_TO_NET",
        "validations": [],
        "annualCtc": js_round(ann_ctc),
        "monthlyCtc": monthly_ctc,
        "grossSalary": gross_salary,
        "netSalary": net_salary,
        "reconciliationVariance": (gross_salary + total_employer) - monthly_ctc,
        "earnings": {
            "basic": basic,
            "da": da,
            "basicPlusDA": basic + da,
            "hra": hra,
            "conveyanceAllowance": conveyance,
            "medicalAllowance": medical,
            "washingAllowance": washing,
            "educationAllowance": education,
            "booksPeriodicals": books,
            "fixedAllowances": conveyance + medical + washing + education + books,
            "specialAllowance": special,
            "otherAllowance": special,
            "grossSalary": gross_salary,
        },
        "deductions": {
            "employeePF": epf["employeePF"],
            "vpf": epf["vpf"],
            "employeeESIC": esic["employeeESIC"],
            "professionalTax": pt,
            "tds": tds_res["monthlyTds"],
            "totalDeductions": total_deductions,
        },
        "employerCosts": {
            "employerPF": employer_pf,
            "employerEPS": epf["employerEPS"],
            "employerEPF": max(0, employer_pf - epf["employerEPS"]),
            "employerGratuity": employer_gratuity,
            "employerESIC": employer_esic,
            "employerBonus": 0,
            "totalEmployerCosts": total_employer,
        },
    }
