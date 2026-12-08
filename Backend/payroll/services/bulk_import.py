import csv
import io
import re
import uuid
from decimal import Decimal
from django.db import transaction
from openpyxl import load_workbook, Workbook

from config.authentication import hash_password
from accounts.models import Department, Employee, UserRole
from recruitment.models import EmployeeStatutoryProfile
from payroll.models import PayrollImportStaging, PayrollLocationPolicy, EmployeeSalaryAssignment


TEMPLATE_HEADERS = [
    "employee_code",
    "first_name",
    "last_name",
    "email",
    "location_code",
    "designation",
    "department",
    "joining_date",
    "target_net_salary",
    "target_annual_ctc",
    "bank_name",
    "bank_account",
    "ifsc",
    "pan",
    "uan",
    "gender",
]

PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
IFSC_RE = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")


def build_template_bytes() -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(TEMPLATE_HEADERS)
    writer.writerow([
        "SH-901",
        "Aarav",
        "Kulkarni",
        "aarav.k@shendeindustries.com",
        "MH-STD",
        "Senior Engineer",
        "Engineering",
        "2026-01-15",
        26000,
        420000,
        "HDFC Bank",
        "50100123456789",
        "HDFC0000123",
        "ABCDE1234F",
        "100123456789",
        "Male",
    ])
    return buf.getvalue().encode("utf-8")


def parse_raw_upload(raw_bytes: bytes, content_type: str = "") -> list:
    if not raw_bytes:
        return []
    if raw_bytes[:2] == b"PK" or "spreadsheetml" in (content_type or "").lower():
        wb = load_workbook(io.BytesIO(raw_bytes), data_only=True)
        ws = wb.active
        rows_iter = ws.iter_rows(values_only=True)
        headers = [str(h or "").strip().lower().replace(" ", "_") for h in next(rows_iter, [])]
        out = []
        for row in rows_iter:
            if not any(row):
                continue
            item = {headers[i]: (row[i] if i < len(row) else "") for i in range(len(headers)) if headers[i]}
            out.append(item)
        return out

    text = raw_bytes.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    return [
        {(k or "").strip().lower().replace(" ", "_"): (v.strip() if isinstance(v, str) else v) for k, v in row.items()}
        for row in reader
    ]


def validate_and_stage(rows: list, uploaded_by=None, file_name="upload.csv", persist: bool = True):
    batch_id = f"BATCH-{uuid.uuid4().hex[:10].upper()}"
    policy_map = {p.code.upper(): p for p in PayrollLocationPolicy.objects.all()}
    valid_rows = []
    errors = []
    warnings = []
    staged_models = []

    for idx, row in enumerate(rows, start=1):
        emp_code = str(row.get("employee_code") or row.get("emp_code") or row.get("empcode") or "").strip()
        first_name = str(row.get("first_name") or row.get("firstname") or row.get("name") or "").strip()
        last_name = str(row.get("last_name") or row.get("lastname") or "").strip()
        email = str(row.get("email") or "").strip().lower() or (f"{emp_code.lower()}@shendeindustries.com" if emp_code else "")

        loc_code = str(row.get("location_code") or row.get("location_policy_code") or "").strip()
        matched_policy = policy_map.get(loc_code.upper()) if loc_code else None

        net_raw = row.get("target_net_salary") or row.get("net_take_home_monthly") or row.get("net_salary") or row.get("netsalary") or 0
        ctc_raw = row.get("target_annual_ctc") or row.get("annual_ctc") or row.get("annualctc") or 0
        try:
            net_val = float(net_raw or 0)
        except ValueError:
            net_val = 0.0
        try:
            ctc_val = float(ctc_raw or 0)
        except ValueError:
            ctc_val = 0.0

        pan = str(row.get("pan") or row.get("pan_number") or "").strip().upper()
        uan = str(row.get("uan") or row.get("uan_number") or "").strip()
        ifsc = str(row.get("ifsc") or row.get("ifsc_code") or "").strip().upper()
        acc = str(row.get("bank_account") or row.get("bank_account_number") or "").strip()
        bank_name = str(row.get("bank_name") or "HDFC Bank").strip()

        row_errs = []
        if not emp_code:
            row_errs.append({"row": idx, "field": "employee_code", "message": "Employee code is required"})
        if not first_name:
            row_errs.append({"row": idx, "field": "first_name", "message": "First name is required"})
        if net_val <= 0 and ctc_val <= 0:
            row_errs.append({"row": idx, "field": "target_net_salary", "message": "Either target_net_salary or target_annual_ctc must be > 0"})
        if pan and not PAN_RE.match(pan):
            row_errs.append({"row": idx, "field": "pan", "message": f"Invalid PAN format: {pan}"})
        if ifsc and not IFSC_RE.match(ifsc):
            row_errs.append({"row": idx, "field": "ifsc", "message": f"Invalid IFSC format: {ifsc}"})

        norm = {
            "employee_code": emp_code,
            "first_name": first_name,
            "last_name": last_name,
            "email": email,
            "designation": str(row.get("designation") or "Associate").strip(),
            "department": str(row.get("department") or "Operations").strip(),
            "joining_date": str(row.get("joining_date") or "").strip() or None,
            "location_code": loc_code or "DEFAULT",
            "location_policy_id": str(matched_policy.id) if matched_policy else None,
            "target_net_salary": net_val,
            "target_annual_ctc": ctc_val if ctc_val > 0 else round(net_val * 14.0),
            "pan_number": pan or None,
            "uan_number": uan or None,
            "bank_account_number": acc or None,
            "ifsc_code": ifsc or "HDFC0000123",
            "bank_name": bank_name,
            "gender": str(row.get("gender") or "Male").strip(),
        }

        if row_errs:
            errors.extend(row_errs)
            v_status = "ERROR"
            msgs = [e["message"] for e in row_errs]
        else:
            valid_rows.append(norm)
            v_status = "VALID"
            msgs = []

        if persist:
            staged_models.append(
                PayrollImportStaging(
                    batch_id=batch_id,
                    file_name=file_name,
                    row_number=idx,
                    raw_data_json=row,
                    mapped_data_json=norm,
                    validation_status=v_status,
                    validation_messages_json=msgs,
                    import_status="STAGED",
                    uploaded_by=str(uploaded_by) if uploaded_by else None,
                )
            )

    if persist and staged_models:
        PayrollImportStaging.objects.bulk_create(staged_models, batch_size=200)

    invalid_row_nums = {e["row"] for e in errors}
    return {
        "batchId": batch_id,
        "summary": {
            "totalRows": len(rows),
            "total": len(rows),
            "validRows": len(valid_rows),
            "invalidRows": len(invalid_row_nums),
            "errorCount": len(errors),
            "warningCount": len(warnings),
        },
        "validRows": valid_rows,
        "errors": errors,
        "warnings": warnings,
    }


def commit_staged_batch(batch_id: str, force: bool = False):
    staged_rows = list(PayrollImportStaging.objects.filter(batch_id=batch_id).order_by("row_number"))
    emp_role = UserRole.objects.filter(name__iexact="EMPLOYEE").first()
    default_dept = Department.objects.first()
    default_pol = PayrollLocationPolicy.objects.filter(is_active=True).first()
    dept_map = {d.name.lower(): d for d in Department.objects.all()}
    pol_map = {str(p.id): p for p in PayrollLocationPolicy.objects.all()}
    pw_hash = hash_password("password123")

    imported = 0
    skipped = 0
    with transaction.atomic():
        for st in staged_rows:
            if st.validation_status == "ERROR" and not force:
                skipped += 1
                st.import_status = "FAILED"
                st.save(update_fields=["import_status"])
                continue
            r = st.mapped_data_json or {}
            emp_code = r.get("employee_code") or f"IMP-{st.row_number:03d}"
            email = (r.get("email") or f"{emp_code.lower()}@shendeindustries.com").lower()
            pol = pol_map.get(r.get("location_policy_id")) or default_pol
            dept = dept_map.get((r.get("department") or "").lower()) or default_dept
            net_val = Decimal(str(r.get("target_net_salary") or 0))
            ctc_val = Decimal(str(r.get("target_annual_ctc") or (float(net_val) * 14)))
            mode = "MODE_A_NET_TO_CTC" if net_val > 0 else "MODE_B_CTC_TO_NET"

            emp, _ = Employee.objects.update_or_create(
                employee_code=emp_code,
                defaults={
                    "first_name": r.get("first_name") or "Employee",
                    "last_name": r.get("last_name") or "",
                    "email": email,
                    "password": pw_hash,
                    "role": emp_role,
                    "department": dept,
                    "designation": r.get("designation") or "Associate",
                    "pan_number": r.get("pan_number"),
                    "uan_number": r.get("uan_number"),
                    "bank_account_number": r.get("bank_account_number"),
                    "ifsc_code": r.get("ifsc_code") or "HDFC0000123",
                    "bank_name": r.get("bank_name") or "HDFC Bank",
                    "location_policy": pol,
                    "calculation_mode": mode,
                    "net_take_home_monthly": net_val,
                    "gender": r.get("gender") or "Male",
                    "is_active": True,
                },
            )
            EmployeeSalaryAssignment.objects.update_or_create(
                employee=emp,
                is_active=True,
                defaults={
                    "location_policy": pol,
                    "calculation_mode": mode,
                    "annual_ctc": ctc_val,
                    "net_take_home_monthly": net_val,
                },
            )
            EmployeeStatutoryProfile.objects.update_or_create(
                employee=emp,
                defaults={
                    "pan_number": r.get("pan_number"),
                    "uan_number": r.get("uan_number"),
                    "bank_account_number": r.get("bank_account_number"),
                    "ifsc_code": r.get("ifsc_code") or "HDFC0000123",
                },
            )
            st.import_status = "COMMITTED"
            st.save(update_fields=["import_status"])
            imported += 1

    return {"batchId": batch_id, "imported": imported, "skipped": skipped, "total": len(staged_rows)}
