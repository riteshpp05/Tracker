import csv
import io
from payroll.models import SalarySlip


FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitise_field(value) -> str:
    """Neutralize CSV/Excel formula injection (OWASP CSV injection prevention)."""
    s = "" if value is None else str(value)
    if s.startswith(FORMULA_PREFIXES):
        return "'" + s
    return s


def generate_bank_transfer_csv(run):
    slips = SalarySlip.objects.select_related("employee").filter(payroll_run=run).order_by(
        "employee__employee_code"
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "Sr No",
        "Employee Code",
        "Beneficiary Name",
        "Account Number",
        "IFSC Code",
        "Bank Name",
        "Payment Mode",
        "Amount",
        "Slip Number",
        "Narration",
    ])
    for idx, slip in enumerate(slips, start=1):
        emp = slip.employee
        mode = "INTERNAL_FT" if (emp.ifsc_code or "").upper().startswith("HDFC") else "NEFT"
        writer.writerow([
            idx,
            sanitise_field(emp.employee_code),
            sanitise_field(emp.full_name),
            sanitise_field(emp.bank_account_number or "PENDING"),
            sanitise_field(emp.ifsc_code or "HDFC0000123"),
            sanitise_field(emp.bank_name or "HDFC Bank"),
            mode,
            int(slip.rounded_net_pay or 0),
            sanitise_field(slip.slip_number),
            sanitise_field(f"SAL {run.month:02d}/{run.year} {emp.employee_code}"),
        ])
    return buf.getvalue()
