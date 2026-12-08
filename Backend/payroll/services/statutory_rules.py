from decimal import Decimal, ROUND_CEILING
from config.utils import js_round

DEFAULT_PT_SLABS = {
    "MAHARASHTRA": {
        "male": [
            {"min": 0, "max": 7500, "amount": 0, "febAmount": 0},
            {"min": 7501, "max": 10000, "amount": 175, "febAmount": 175},
            {"min": 10001, "max": None, "amount": 200, "febAmount": 300},
        ],
        "female": [
            {"min": 0, "max": 25000, "amount": 0, "febAmount": 0},
            {"min": 25001, "max": None, "amount": 200, "febAmount": 300},
        ],
    },
    "KARNATAKA": {
        "all": [
            {"min": 0, "max": 24999, "amount": 0, "febAmount": 0},
            {"min": 25000, "max": None, "amount": 200, "febAmount": 200},
        ]
    },
    "GUJARAT": {
        "all": [
            {"min": 0, "max": 12000, "amount": 0, "febAmount": 0},
            {"min": 12001, "max": None, "amount": 200, "febAmount": 200},
        ]
    },
    "MADHYA PRADESH": {
        "all": [
            {"min": 0, "max": 18750, "amount": 0, "febAmount": 0},
            {"min": 18751, "max": 25000, "amount": 125, "febAmount": 125},
            {"min": 25001, "max": 33333, "amount": 166, "febAmount": 166},
            {"min": 33334, "max": None, "amount": 208, "febAmount": 212},
        ]
    },
    "TAMIL NADU": {
        "all": [
            {"min": 0, "max": 21000, "amount": 0, "febAmount": 0},
            {"min": 21001, "max": 30000, "amount": 135, "febAmount": 135},
            {"min": 30001, "max": 45000, "amount": 315, "febAmount": 315},
            {"min": 45001, "max": 60000, "amount": 690, "febAmount": 690},
            {"min": 60001, "max": 75000, "amount": 1025, "febAmount": 1025},
            {"min": 75001, "max": None, "amount": 1250, "febAmount": 1250},
        ]
    },
    "DELHI": {"all": [{"min": 0, "max": None, "amount": 0, "febAmount": 0}]},
    "HARYANA": {"all": [{"min": 0, "max": None, "amount": 0, "febAmount": 0}]},
    "UTTAR PRADESH": {"all": [{"min": 0, "max": None, "amount": 0, "febAmount": 0}]},
}

STATE_CODE_ALIASES = {
    "MH": "MAHARASHTRA",
    "KA": "KARNATAKA",
    "GJ": "GUJARAT",
    "MP": "MADHYA PRADESH",
    "TN": "TAMIL NADU",
    "DL": "DELHI",
    "HR": "HARYANA",
    "UP": "UTTAR PRADESH",
}


def _ceil_rupee(val: Decimal) -> int:
    return int(val.to_integral_value(rounding=ROUND_CEILING))


def calculate_epf(
    basic_plus_da,
    ceiling_mode="15000",
    vpf_amount=0,
    employee_rate=0.12,
    employer_rate=0.13,
    pf_applicable=True,
    is_post_2014_high_wage_eps_exempt=False,
):
    wage = max(0.0, float(basic_plus_da or 0))
    if not pf_applicable or wage <= 0:
        return {
            "pfWage": 0,
            "employeePF": 0,
            "vpf": 0,
            "employerEPS": 0,
            "employerEPF": 0,
            "edli": 0,
            "adminCharges": 0,
            "totalEmployerPF": 0,
            "isCapped": False,
            "complianceFlag": None,
        }

    mode_str = "15000" if ceiling_mode in (False, None, "15000", "STATUTORY") else ("ACTUAL" if ceiling_mode is True else str(ceiling_mode).upper())
    compliance_flag = None
    if mode_str == "25000":
        cap = 25000.0
        pf_wage = min(wage, cap)
        is_capped = wage > cap
        compliance_flag = "[COMPLIANCE_REVIEW_REQUIRED] ₹25,000 wage ceiling is an employer policy option pending statutory notification."
    elif mode_str == "ACTUAL":
        pf_wage = wage
        is_capped = False
    else:
        cap = 15000.0
        pf_wage = min(wage, cap)
        is_capped = wage > cap

    emp_pf = max(0, js_round(pf_wage * float(employee_rate)))
    vpf = max(0, js_round(float(vpf_amount or 0)))

    eps_wage = min(pf_wage, 15000.0)
    if is_post_2014_high_wage_eps_exempt and wage > 15000:
        eps = 0
    else:
        eps = max(0, js_round(eps_wage * 0.0833))

    employer_12_total = max(0, js_round(pf_wage * float(employee_rate)))
    if eps > employer_12_total:
        eps = employer_12_total
    employer_epf = max(0, employer_12_total - eps)

    edli = max(0, js_round(eps_wage * 0.005))
    admin_charges = max(0, js_round(pf_wage * 0.005))
    total_employer = max(0, employer_epf + eps + edli + admin_charges)

    return {
        "pfWage": js_round(pf_wage),
        "employeePF": emp_pf,
        "vpf": vpf,
        "employerEPS": eps,
        "employerEPF": employer_epf,
        "edli": edli,
        "adminCharges": admin_charges,
        "totalEmployerPF": total_employer,
        "isCapped": is_capped,
        "complianceFlag": compliance_flag,
    }


def calculate_esic(
    gross_salary,
    esic_applicable=True,
    wage_limit=21000,
    emp_rate=0.0075,
    employer_rate=0.0325,
):
    gross = Decimal(str(max(0.0, float(gross_salary or 0))))
    limit = Decimal(str(wage_limit or 21000))
    if not esic_applicable or gross <= 0 or gross > limit:
        return {
            "applicable": False,
            "employeeESIC": 0,
            "employerESIC": 0,
            "totalESIC": 0,
        }

    # Rule 50 symmetric ceiling rounding to next whole rupee
    emp_esic = _ceil_rupee(gross * Decimal(str(emp_rate)))
    employer_esic = _ceil_rupee(gross * Decimal(str(employer_rate)))
    return {
        "applicable": True,
        "employeeESIC": emp_esic,
        "employerESIC": employer_esic,
        "totalESIC": emp_esic + employer_esic,
    }


def calculate_professional_tax(
    monthly_gross,
    state="Maharashtra",
    month=1,
    gender="Male",
    pt_applicable=True,
    custom_slabs=None,
):
    if not pt_applicable:
        return 0
    gross = float(monthly_gross or 0)
    if gross <= 0:
        return 0
    is_feb = int(month or 1) == 2

    if isinstance(custom_slabs, list) and len(custom_slabs) > 0:
        for slab in custom_slabs:
            s_min = float(slab.get("min", 0))
            s_max = slab.get("max")
            if gross >= s_min and (s_max is None or gross <= float(s_max)):
                if is_feb and slab.get("febAmount") is not None:
                    return int(slab["febAmount"])
                return int(slab.get("amount", 0))
        return 0

    raw_state = str(state or "Maharashtra").strip().upper()
    norm_state = STATE_CODE_ALIASES.get(raw_state, raw_state)
    state_cfg = DEFAULT_PT_SLABS.get(norm_state)
    if not state_cfg:
        return 200 if gross > 10000 else 0

    g_key = str(gender or "Male").strip().lower()
    if "female" in g_key and "female" in state_cfg:
        slabs = state_cfg["female"]
    elif "male" in state_cfg:
        slabs = state_cfg["male"]
    else:
        slabs = state_cfg.get("all", [])

    for slab in slabs:
        s_min = float(slab["min"])
        s_max = slab["max"]
        if gross >= s_min and (s_max is None or gross <= float(s_max)):
            return int(slab["febAmount"] if is_feb and slab.get("febAmount") is not None else slab["amount"])
    return 0


def _tax_slabs_calc(taxable: float, slabs):
    tax = 0.0
    for low, high, rate in slabs:
        if taxable <= low:
            break
        slice_amt = (min(taxable, high) if high is not None else taxable) - low
        if slice_amt > 0:
            tax += slice_amt * rate
    return tax


def calculate_tds(
    projected_annual_gross,
    regime="NEW",
    ay="AY_2026_27",
    month=4,
    ytd_tax_paid=0,
    months_remaining=None,
):
    gross = max(0.0, float(projected_annual_gross or 0))
    reg = str(regime or "NEW").upper()
    if reg == "OLD":
        std_ded = 50000.0
        taxable = max(0.0, gross - std_ded)
        slabs = [
            (0, 250000, 0.0),
            (250000, 500000, 0.05),
            (500000, 1000000, 0.20),
            (1000000, None, 0.30),
        ]
        base_tax = _tax_slabs_calc(taxable, slabs)
        if taxable <= 500000:
            base_tax = 0.0
    else:
        std_ded = 75000.0
        taxable = max(0.0, gross - std_ded)
        if str(ay) == "AY_2025_26":
            slabs = [
                (0, 300000, 0.0),
                (300000, 700000, 0.05),
                (700000, 1000000, 0.10),
                (1000000, 1200000, 0.15),
                (1200000, 1500000, 0.20),
                (1500000, None, 0.30),
            ]
            base_tax = _tax_slabs_calc(taxable, slabs)
            if taxable <= 700000:
                base_tax = 0.0
        else:
            # AY 2026-27 (Finance Act 2025 slabs, 87A rebate up to 12L taxable / 12.75L gross)
            slabs = [
                (0, 400000, 0.0),
                (400000, 800000, 0.05),
                (800000, 1200000, 0.10),
                (1200000, 1600000, 0.15),
                (1600000, 2000000, 0.20),
                (2000000, 2400000, 0.25),
                (2400000, None, 0.30),
            ]
            base_tax = _tax_slabs_calc(taxable, slabs)
            if taxable <= 1200000:
                base_tax = 0.0
            else:
                # Marginal relief near 12L threshold
                excess_income = taxable - 1200000.0
                if base_tax > excess_income:
                    base_tax = excess_income

    cess = base_tax * 0.04
    annual_tax = js_round(base_tax + cess)

    if months_remaining is None:
        m = int(month or 4)
        fy_idx = (m - 4) % 12  # Apr=0 .. Mar=11
        months_remaining = max(1, 12 - fy_idx)

    remaining_tax = max(0, annual_tax - js_round(float(ytd_tax_paid or 0)))
    monthly_tds = js_round(remaining_tax / months_remaining)

    return {
        "regime": reg,
        "assessmentYear": ay,
        "projectedAnnualGross": js_round(gross),
        "standardDeduction": js_round(std_ded),
        "taxableIncome": js_round(taxable),
        "annualTax": annual_tax,
        "monthlyTds": monthly_tds,
    }
