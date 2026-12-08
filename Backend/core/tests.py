import datetime
from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import Employee
from projects.models import ProjectMaster, TicketMaster, TaskMaster
from payroll.models import PayrollRun, SalarySlip
from payroll.services.statutory_rules import (
    calculate_epf,
    calculate_esic,
    calculate_professional_tax,
    calculate_tds,
)
from payroll.services.ctc_reconciliation import decompose_from_net_salary, reconcile_from_annual_ctc
from payroll.services.bank_export import sanitise_field
from payroll.services.payroll_pilot import diagnose_root_cause


class PatilOneDRFTestSuite(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_db")

    def setUp(self):
        self.client = APIClient()

    def _login(self, email: str, password: str = "password123") -> str:
        res = self.client.post("/api/auth/login", {"email": email, "password": password}, format="json")
        self.assertEqual(res.status_code, 200, res.data)
        return res.data["accessToken"]

    def test_health_and_geofences(self):
        h = self.client.get("/health")
        self.assertEqual(h.status_code, 200)
        self.assertEqual(h.data["status"], "OK")
        self.assertEqual(h.data["database"], "sqlite3")

        g = self.client.get("/api/enterprise/geofences")
        self.assertEqual(g.status_code, 200)
        codes = [x["code"] for x in g.data["data"]]
        self.assertIn("SHENDE-BANER-HQ", codes)

    def test_auth_refresh_and_superadmin_guard(self):
        login = self.client.post(
            "/api/auth/login",
            {"email": "admin@shendeindustries.com", "password": "password123"},
            format="json",
        )
        self.assertEqual(login.status_code, 200)
        refresh = self.client.post(
            "/api/auth/refresh-token",
            {"refreshToken": login.data["refreshToken"]},
            format="json",
        )
        self.assertEqual(refresh.status_code, 200)
        self.assertIn("accessToken", refresh.data)

        # Protect super admin deactivation
        admin_emp = Employee.objects.get(email="admin@shendeindustries.com")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['accessToken']}")
        del_res = self.client.delete(f"/api/employees/{admin_emp.employee_id}")
        self.assertEqual(del_res.status_code, 403)

    def test_payroll_statutory_engine_precision(self):
        # EPF 15k cap, ACTUAL, low-wage non-negative, 25k compliance flag
        epf_15k = calculate_epf(15000, "15000")
        self.assertEqual(epf_15k["employeePF"], 1800)
        self.assertEqual(epf_15k["employerEPS"], 1250)
        self.assertEqual(epf_15k["employerEPF"], 550)
        self.assertIsNone(epf_15k["complianceFlag"])

        epf_act = calculate_epf(50000, "ACTUAL")
        self.assertEqual(epf_act["employeePF"], 6000)
        self.assertEqual(epf_act["employerEPS"], 1250)
        self.assertEqual(epf_act["employerEPF"], 4750)

        epf_1 = calculate_epf(1, "15000")
        self.assertGreaterEqual(epf_1["employerEPF"], 0)

        epf_25k = calculate_epf(30000, "25000")
        self.assertIn("[COMPLIANCE_REVIEW_REQUIRED]", epf_25k["complianceFlag"])

        # ESIC Rule 50 ceiling symmetry
        esic = calculate_esic(18500)
        self.assertTrue(esic["applicable"])
        self.assertEqual(esic["employeeESIC"], 139)
        self.assertEqual(esic["employerESIC"], 602)

        # PT MH Male Feb vs Female threshold
        self.assertEqual(calculate_professional_tax(30000, state="MH", month=2, gender="Male"), 300)
        self.assertEqual(calculate_professional_tax(24000, state="MH", month=2, gender="Female"), 0)

        # TDS AY 2026-27 zero tax up to 12.75L
        tds_zero = calculate_tds(1275000, regime="NEW", ay="AY_2026_27")
        self.assertEqual(tds_zero["annualTax"], 0)

        # Bank CSV formula injection neutralization
        self.assertEqual(sanitise_field("=SUM(A1:A2)"), "'=SUM(A1:A2)")
        self.assertEqual(sanitise_field("Vikram Patil"), "Vikram Patil")

    def test_mode_a_and_b_zero_rupee_invariant(self):
        policy = {
            "code": "TEST-POL",
            "state_code": "MH",
            "basic_calculation_mode": "PERCENT_OF_NET",
            "basic_percent_of_net": 50,
            "da_fixed_amount": 2500,
            "hra_percent_of_basic_da": 5,
            "washing_allowance": 1000,
            "education_allowance": 1000,
            "conveyance_allowance": 1500,
            "medical_allowance": 1000,
            "books_periodicals": 1000,
            "pf_ceiling_mode": "ACTUAL",
            "employee_pf_rate": 0.12,
            "employer_pf_rate": 0.13,
            "bonus_rate": 0.0833,
            "gratuity_rate": 0.0481,
        }
        for net in (18000, 26000, 50000, 112000):
            res = decompose_from_net_salary(net, policy=policy, month=6, gender="Male")
            self.assertTrue(res["isValid"])
            self.assertEqual(res["grossSalary"] + res["employerCosts"]["totalEmployerCosts"], res["monthlyCtc"])

        low = decompose_from_net_salary(15000, policy=policy)
        self.assertFalse(low["isValid"])
        self.assertEqual(low["validations"][0]["code"], "NET_TOO_LOW")

        res_b = reconcile_from_annual_ctc(900000, policy=policy, month=5)
        self.assertEqual(res_b["grossSalary"] + res_b["employerCosts"]["totalEmployerCosts"], res_b["monthlyCtc"])

    def test_payroll_run_lifecycle_maker_checker_and_idor(self):
        hr_tok = self._login("hr@shendeindustries.com")
        admin_tok = self._login("admin@shendeindustries.com")
        emp_tok = self._login("employee@shendeindustries.com")

        # HR creates draft Nov 2026, submits, and attempts self-approval -> 403
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {hr_tok}")
        draft = self.client.post("/api/payroll/runs/draft", {"month": 11, "year": 2026}, format="json")
        self.assertEqual(draft.status_code, 200)
        run_id = draft.data["data"]["runId"]

        sub = self.client.post(f"/api/payroll/runs/{run_id}/submit")
        self.assertEqual(sub.status_code, 200)

        self_app = self.client.post(f"/api/payroll/runs/{run_id}/approve", {}, format="json")
        self.assertEqual(self_app.status_code, 403)

        # Admin approves and finalizes
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {admin_tok}")
        app_res = self.client.post(f"/api/payroll/runs/{run_id}/approve", {"approvalNotes": "OK"}, format="json")
        self.assertEqual(app_res.status_code, 200)
        fin_res = self.client.post(f"/api/payroll/runs/{run_id}/finalize")
        self.assertEqual(fin_res.status_code, 200)

        exp = self.client.get(f"/api/payroll/runs/{run_id}/bank-export")
        self.assertEqual(exp.status_code, 200)
        self.assertIn(b"Beneficiary Name", exp.content)
        self.assertIn(b"HDFC0000123", exp.content)

        # Employee views own slips & blocked from peer slip
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {emp_tok}")
        my_slips = self.client.get("/api/payroll/my-slips")
        self.assertEqual(my_slips.status_code, 200)
        self.assertIn("payment_days", my_slips.data["data"][0])
        own_id = my_slips.data["data"][0]["id"]
        own_detail = self.client.get(f"/api/payroll/slips/{own_id}")
        self.assertEqual(own_detail.status_code, 200)
        self.assertIn("slip", own_detail.data["data"])
        self.assertIn("earnings", own_detail.data["data"])
        self.assertIn("deductions", own_detail.data["data"])
        self.assertIn("employerContributions", own_detail.data["data"])

        other_slip = SalarySlip.objects.exclude(employee__email="employee@shendeindustries.com").first()
        self.assertEqual(self.client.get(f"/api/payroll/slips/{other_slip.id}").status_code, 403)

    def test_bulk_import_300_and_kredily_pilot(self):
        hr_tok = self._login("hr@shendeindustries.com")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {hr_tok}")

        lines = ["employee_code,first_name,last_name,location_code,designation,department,joining_date,target_net_salary,target_annual_ctc,bank_name,bank_account,ifsc,pan,uan,gender"]
        for i in range(1, 51):
            lines.append(f"EMP{1000+i},Test{i},User,BRANCH-01,Engineer,Engineering,2026-01-15,{25000+i*100},450000,HDFC Bank,50100{i:06d},HDFC0001234,ABCDE{1000+i}Z,10123456{i:04d},Male")
        csv_bytes = "\n".join(lines).encode("utf-8")

        prev = self.client.post("/api/payroll/bulk-import/preview", data=csv_bytes, content_type="application/octet-stream")
        self.assertEqual(prev.status_code, 200)
        self.assertEqual(prev.data["summary"]["totalRows"], 50)
        self.assertEqual(prev.data["summary"]["validRows"], 50)

        diag = diagnose_root_cause("employeeDeductions", 1800, 3600)
        self.assertEqual(diag["category"], "EPF_CEILING_TREATMENT")

    def test_careers_ats_and_onboarding_flow(self):
        jobs = self.client.get("/api/public/careers/jobs").data
        self.assertGreaterEqual(len(jobs), 3)

        app = self.client.post(
            "/api/public/careers/apply",
            {
                "jobId": jobs[0]["id"],
                "fullName": "Meera Joshi",
                "email": "meera.ats@example.com",
                "phone": "+91 9876543210",
                "experienceYears": 5,
            },
            format="json",
        )
        self.assertEqual(app.status_code, 201)
        tcode = app.data["tracking_code"]
        app_id = app.data["applicationId"]

        # Track anonymously
        trk = self.client.get(f"/api/public/careers/track/{tcode}")
        self.assertEqual(trk.status_code, 200)
        self.assertEqual(trk.data["stage"], "SCREENING")

        # HR onboards candidate
        hr_tok = self._login("hr@shendeindustries.com")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {hr_tok}")
        self.client.put(f"/api/recruitment/applications/{app_id}/stage", {"stage": "OFFER"}, format="json")
        onb = self.client.post(
            f"/api/recruitment/applications/{app_id}/onboard",
            {"designation": "Senior Engineer", "salaryMode": "MODE_A_NET_TO_CTC", "targetNetMonthly": 30000},
            format="json",
        )
        self.assertEqual(onb.status_code, 201)
        self.assertTrue(onb.data["emp_code"].startswith("SH-"))

    def test_timesheet_reports_and_xlsx_export(self):
        admin_tok = self._login("admin@shendeindustries.com")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {admin_tok}")

        rep = self.client.get("/api/timesheet-report")
        self.assertEqual(rep.status_code, 200)
        self.assertGreaterEqual(rep.data["pagination"]["totalCount"], 2)

        exp = self.client.get("/api/timesheet-report/export?exportMode=item")
        self.assertEqual(exp.status_code, 200)
        self.assertTrue(exp.content.startswith(b"PK"))  # valid XLSX zip container

    def test_core_modules_and_workforce_endpoints(self):
        admin_tok = self._login("admin@shendeindustries.com")
        emp_tok = self._login("employee@shendeindustries.com")

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {admin_tok}")
        self.assertEqual(self.client.get("/api/settings").status_code, 200)
        self.assertEqual(self.client.get("/api/employees").status_code, 200)
        self.assertEqual(self.client.get("/api/clients").status_code, 200)
        self.assertEqual(self.client.get("/api/projects").status_code, 200)
        self.assertEqual(self.client.get("/api/tickets").status_code, 200)
        self.assertEqual(self.client.get("/api/tasks").status_code, 200)
        self.assertEqual(self.client.get("/api/audit").status_code, 200)
        self.assertEqual(self.client.get("/api/notifications").status_code, 200)
        self.assertEqual(self.client.get("/api/payroll/location-policies").status_code, 200)

        # Employee attendance punch-in -> break -> check-out
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {emp_tok}")
        self.assertEqual(self.client.get("/api/attendance/today").status_code, 200)
        punch = self.client.post(
            "/api/attendance/check-in",
            {"latitude": 18.559, "longitude": 73.7868},
            format="json",
        )
        self.assertEqual(punch.status_code, 201)
        self.assertEqual(punch.data["data"]["work_mode"], "OFFICE")
        self.assertEqual(self.client.post("/api/attendance/break/start", {"breakType": "TEA"}, format="json").status_code, 201)
        self.assertEqual(self.client.post("/api/attendance/break/end").status_code, 200)
        self.assertEqual(self.client.post("/api/attendance/check-out", {}, format="json").status_code, 200)

        # Employee leave apply & HR approve
        types_res = self.client.get("/api/leaves/types")
        self.assertEqual(types_res.status_code, 200)
        apply_res = self.client.post(
            "/api/leaves/apply",
            {
                "leaveTypeId": types_res.data[0]["id"],
                "startDate": "2026-12-20",
                "endDate": "2026-12-21",
                "totalDays": 2,
                "reason": "Family event",
            },
            format="json",
        )
        self.assertEqual(apply_res.status_code, 201)
        req_id = apply_res.data["request"]["id"]

        hr_tok = self._login("hr@shendeindustries.com")
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {hr_tok}")
        self.assertEqual(self.client.post(f"/api/leaves/approve/{req_id}", {"comments": "Approved"}, format="json").status_code, 200)
