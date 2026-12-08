import datetime
import uuid
from decimal import Decimal
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from config.authentication import hash_password
from config.utils import js_round
from accounts.models import (
    Organization,
    CompanySettings,
    UserRole,
    Permission,
    RolePermission,
    Department,
    Designation,
    Employee,
)
from core.models import SystemSetting, Notification, AuditLog
from projects.models import (
    ClientMaster,
    ProjectStatus,
    ProjectMaster,
    ProjectManagerAssignment,
    ProjectAssignment,
    TicketStatus,
    TicketMaster,
    TicketAssignment,
    TicketManagerScope,
    TaskMaster,
)
from timesheets.models import TimesheetStatus, DailyTimesheetEntry
from workforce.models import (
    LeaveType,
    LeaveBalance,
    LeaveRequest,
    TravelRequest,
    ExpenseClaim,
    OfficeGeofence,
    CompanyHoliday,
    CompanyAnnouncement,
    CompanyDocument,
)
from recruitment.models import RecruitmentJob, JobPosting, JobApplication, EmployeeStatutoryProfile
from payroll.models import (
    PayrollComponent,
    SalaryStructure,
    SalaryStructureItem,
    PayrollLocationPolicy,
    PayrollLocationPolicyHistory,
    EmployeeSalaryAssignment,
    PayrollStatutoryConfig,
    PayrollRun,
    SalarySlip,
)
from payroll.services.calculation_engine import calculate_employee_slip


class Command(BaseCommand):
    help = "Seed SQLite3 database with Shende Industries / PatilOne Enterprise data"

    def handle(self, *args, **options):
        pw_hash = hash_password("password123")
        with transaction.atomic():
            org, _ = Organization.objects.get_or_create(
                org_code="SIPL",
                defaults={
                    "name": "Shende Industries Pvt. Ltd.",
                    "legal_name": "Shende Industries Private Limited",
                    "gstin": "27AABCS1429B1ZS",
                    "pan": "AABCS1429B",
                    "tan": "PNES14290C",
                    "pf_establishment_code": "PUPUN1234567000",
                    "esic_employer_code": "31001234560000999",
                    "city": "Pune",
                    "state": "Maharashtra",
                    "address": "Off. No. 6, 2nd Flr, Aditi Commerce, Baner Rd, Pune 411045",
                    "email": "careers@shendeindustries.com",
                    "website": "https://shendeindustries.com",
                },
            )
            CompanySettings.objects.get_or_create(
                organization=org,
                defaults={"company_name": org.name, "working_hours_per_day": Decimal("8.00"), "working_days_per_week": 6},
            )

            # Roles
            roles = {}
            for rid, rname in [(1, "ADMIN"), (2, "HR"), (3, "MANAGER"), (4, "EMPLOYEE")]:
                obj, _ = UserRole.objects.get_or_create(id=rid, defaults={"name": rname})
                if obj.name != rname:
                    obj.name = rname
                    obj.save()
                roles[rname] = obj

            # Departments
            depts = {}
            for dname in [
                "Executive Management",
                "Human Resources",
                "Engineering",
                "Industrial Automation",
                "Logistics & Delivery",
                "Quality Assurance",
            ]:
                d, _ = Department.objects.get_or_create(name=dname, defaults={"description": f"{dname} Department"})
                depts[dname] = d

            # Designations
            for des_name, lvl in [
                ("Managing Director & CEO", 10),
                ("Head of Human Resources", 9),
                ("General Manager - Operations", 8),
                ("Engineering Manager", 7),
                ("Lead Automation Engineer", 6),
                ("Senior Full-Stack Engineer", 5),
                ("Software Engineer", 4),
                ("Quality Analyst", 4),
                ("Operations Executive", 3),
            ]:
                Designation.objects.get_or_create(name=des_name, defaults={"level": lvl})

            # Permissions
            for pname in ["manage_users", "manage_projects", "approve_timesheets", "manage_payroll", "view_reports"]:
                p, _ = Permission.objects.get_or_create(name=pname)
                RolePermission.objects.get_or_create(role=roles["ADMIN"], permission=p)

            # Location Policies
            policies = {}
            pol_defs = [
                {
                    "id": uuid.UUID("a1000000-0000-0000-0000-000000000001"),
                    "code": "BRANCH-01",
                    "name": "Pune Baner Corporate HQ (Maharashtra)",
                    "state_code": "MH",
                    "city": "Pune",
                    "basic_calculation_mode": "PERCENT_OF_NET",
                    "basic_percent_of_net": Decimal("50.00"),
                    "da_fixed_amount": Decimal("2500.00"),
                    "hra_percent_of_basic_da": Decimal("5.00"),
                    "washing_allowance": Decimal("1000.00"),
                    "education_allowance": Decimal("1000.00"),
                    "conveyance_allowance": Decimal("1500.00"),
                    "medical_allowance": Decimal("1000.00"),
                    "books_periodicals": Decimal("1000.00"),
                    "pf_ceiling_mode": "15000",
                },
                {
                    "id": uuid.UUID("a1000000-0000-0000-0000-000000000002"),
                    "code": "BRANCH-02",
                    "name": "Chakan Automation Plant (Maharashtra)",
                    "state_code": "MH",
                    "city": "Pune",
                    "basic_calculation_mode": "PERCENT_OF_NET",
                    "basic_percent_of_net": Decimal("50.00"),
                    "da_fixed_amount": Decimal("3000.00"),
                    "hra_percent_of_basic_da": Decimal("5.00"),
                    "washing_allowance": Decimal("1200.00"),
                    "education_allowance": Decimal("1000.00"),
                    "conveyance_allowance": Decimal("1750.00"),
                    "medical_allowance": Decimal("1250.00"),
                    "books_periodicals": Decimal("1000.00"),
                    "pf_ceiling_mode": "ACTUAL",
                },
                {
                    "id": uuid.UUID("a1000000-0000-0000-0000-000000000003"),
                    "code": "BRANCH-03",
                    "name": "Indore Packaging Plant (Madhya Pradesh)",
                    "state_code": "MP",
                    "city": "Indore",
                    "basic_calculation_mode": "PERCENT_OF_NET",
                    "basic_percent_of_net": Decimal("45.00"),
                    "da_fixed_amount": Decimal("2000.00"),
                    "hra_percent_of_basic_da": Decimal("10.00"),
                    "washing_allowance": Decimal("800.00"),
                    "education_allowance": Decimal("800.00"),
                    "conveyance_allowance": Decimal("1200.00"),
                    "medical_allowance": Decimal("1000.00"),
                    "books_periodicals": Decimal("500.00"),
                    "pf_ceiling_mode": "15000",
                },
                {
                    "id": uuid.UUID("a1000000-0000-0000-0000-000000000004"),
                    "code": "MH-STD",
                    "name": "Maharashtra Standard CTC Structure",
                    "state_code": "MH",
                    "city": "Pune",
                    "basic_calculation_mode": "PERCENT_OF_CTC",
                    "basic_percent_of_net": Decimal("45.00"),
                    "da_fixed_amount": Decimal("0.00"),
                    "hra_percent_of_basic_da": Decimal("40.00"),
                    "conveyance_allowance": Decimal("1600.00"),
                    "medical_allowance": Decimal("1250.00"),
                    "pf_ceiling_mode": "15000",
                },
            ]
            for pd in pol_defs:
                pid = pd.pop("id")
                pol, created = PayrollLocationPolicy.objects.update_or_create(code=pd["code"], defaults={"id": pid, **pd})
                policies[pd["code"]] = pol
                if not PayrollLocationPolicyHistory.objects.filter(policy=pol).exists():
                    PayrollLocationPolicyHistory.objects.create(
                        policy=pol,
                        version=1,
                        snapshot_json={"code": pol.code, "name": pol.name, "state_code": pol.state_code, "da_fixed_amount": float(pol.da_fixed_amount)},
                        changed_by="System Seed",
                        change_reason="Initial seeded corporate location policy",
                    )

            # Employees SH-001..SH-006
            emp_defs = [
                {
                    "employee_id": uuid.UUID("e0000000-0000-0000-0000-000000000001"),
                    "employee_code": "SH-001",
                    "first_name": "Ritesh",
                    "last_name": "Shende",
                    "email": "admin@shendeindustries.com",
                    "role": roles["ADMIN"],
                    "department": depts["Executive Management"],
                    "designation": "Managing Director & CEO",
                    "gender": "Male",
                    "pan_number": "AAACS1001A",
                    "uan_number": "100100100101",
                    "bank_account_number": "50100000001001",
                    "ifsc_code": "HDFC0000123",
                    "bank_name": "HDFC Bank",
                    "location_policy": policies["MH-STD"],
                    "calculation_mode": "MODE_B_CTC_TO_NET",
                    "net_take_home_monthly": Decimal("0"),
                    "annual_ctc": Decimal("2400000"),
                },
                {
                    "employee_id": uuid.UUID("e0000000-0000-0000-0000-000000000002"),
                    "employee_code": "SH-002",
                    "first_name": "Priya",
                    "last_name": "Deshmukh",
                    "email": "hr@shendeindustries.com",
                    "role": roles["HR"],
                    "department": depts["Human Resources"],
                    "designation": "Head of Human Resources",
                    "gender": "Female",
                    "pan_number": "AAACS1002B",
                    "uan_number": "100100100102",
                    "bank_account_number": "50100000001002",
                    "ifsc_code": "HDFC0000123",
                    "bank_name": "HDFC Bank",
                    "location_policy": policies["BRANCH-01"],
                    "calculation_mode": "MODE_B_CTC_TO_NET",
                    "net_take_home_monthly": Decimal("0"),
                    "annual_ctc": Decimal("1200000"),
                },
                {
                    "employee_id": uuid.UUID("e0000000-0000-0000-0000-000000000003"),
                    "employee_code": "SH-003",
                    "first_name": "Suresh",
                    "last_name": "Kulkarni",
                    "email": "manager@shendeindustries.com",
                    "role": roles["MANAGER"],
                    "department": depts["Industrial Automation"],
                    "designation": "General Manager - Operations",
                    "gender": "Male",
                    "pan_number": "AAACS1003C",
                    "uan_number": "100100100103",
                    "bank_account_number": "50100000001003",
                    "ifsc_code": "HDFC0000123",
                    "bank_name": "HDFC Bank",
                    "location_policy": policies["BRANCH-01"],
                    "calculation_mode": "MODE_B_CTC_TO_NET",
                    "net_take_home_monthly": Decimal("0"),
                    "annual_ctc": Decimal("1500000"),
                },
                {
                    "employee_id": uuid.UUID("e0000000-0000-0000-0000-000000000004"),
                    "employee_code": "SH-004",
                    "first_name": "Vikram",
                    "last_name": "Patil",
                    "email": "employee@shendeindustries.com",
                    "role": roles["EMPLOYEE"],
                    "department": depts["Logistics & Delivery"],
                    "designation": "Lead Automation Engineer",
                    "gender": "Male",
                    "pan_number": "AAACS1004D",
                    "uan_number": "100100100104",
                    "bank_account_number": "50100000001004",
                    "ifsc_code": "HDFC0000123",
                    "bank_name": "HDFC Bank",
                    "location_policy": policies["BRANCH-01"],
                    "calculation_mode": "MODE_A_NET_TO_CTC",
                    "net_take_home_monthly": Decimal("42000"),
                    "annual_ctc": Decimal("680000"),
                },
                {
                    "employee_id": uuid.UUID("e0000000-0000-0000-0000-000000000005"),
                    "employee_code": "SH-005",
                    "first_name": "Sneha",
                    "last_name": "Joshi",
                    "email": "sneha.joshi@shendeindustries.com",
                    "role": roles["EMPLOYEE"],
                    "department": depts["Engineering"],
                    "designation": "Senior Full-Stack Engineer",
                    "gender": "Female",
                    "pan_number": "AAACS1005E",
                    "uan_number": "100100100105",
                    "bank_account_number": "50100000001005",
                    "ifsc_code": "HDFC0000123",
                    "bank_name": "HDFC Bank",
                    "location_policy": policies["BRANCH-02"],
                    "calculation_mode": "MODE_B_CTC_TO_NET",
                    "net_take_home_monthly": Decimal("0"),
                    "annual_ctc": Decimal("960000"),
                },
                {
                    "employee_id": uuid.UUID("e0000000-0000-0000-0000-000000000006"),
                    "employee_code": "SH-006",
                    "first_name": "Rohan",
                    "last_name": "Mehta",
                    "email": "rohan.mehta@shendeindustries.com",
                    "role": roles["EMPLOYEE"],
                    "department": depts["Quality Assurance"],
                    "designation": "Quality Analyst",
                    "gender": "Male",
                    "pan_number": "AAACS1006F",
                    "uan_number": "100100100106",
                    "bank_account_number": "50100000001006",
                    "ifsc_code": "HDFC0000123",
                    "bank_name": "HDFC Bank",
                    "location_policy": policies["BRANCH-03"],
                    "calculation_mode": "MODE_A_NET_TO_CTC",
                    "net_take_home_monthly": Decimal("18500"),
                    "annual_ctc": Decimal("300000"),
                },
            ]

            emps = {}
            for ed in emp_defs:
                ann_ctc = ed.pop("annual_ctc")
                eid = ed.pop("employee_id")
                ed["password"] = pw_hash
                ed["joining_date"] = datetime.date(2024, 4, 1)
                emp, _ = Employee.objects.update_or_create(employee_code=ed["employee_code"], defaults={"employee_id": eid, **ed})
                emps[ed["employee_code"]] = (emp, ann_ctc)

            # Wire manager relationships
            for code in ("SH-004", "SH-005", "SH-006"):
                e_obj = emps[code][0]
                e_obj.module_manager = emps["SH-003"][0]
                e_obj.reporting_manager = emps["SH-003"][0]
                e_obj.save(update_fields=["module_manager", "reporting_manager"])

            # Status lookups
            p_statuses = {}
            for sname in ["Planned", "In Progress", "On Hold", "Completed"]:
                ps, _ = ProjectStatus.objects.get_or_create(name=sname)
                p_statuses[sname] = ps

            t_statuses = {}
            for sname in ["Open", "In Progress", "Pending", "Resolved", "Closed"]:
                ts, _ = TicketStatus.objects.get_or_create(name=sname)
                t_statuses[sname] = ts

            ts_statuses = {}
            for sname in [
                "Draft",
                "Submitted",
                "Manager_Approved",
                "Manager_Rejected",
                "Admin_Approved",
                "Admin_Rejected",
                "Partially_Approved",
                "Locked",
                "Saved",
                "Approved",
                "Rejected",
            ]:
                st, _ = TimesheetStatus.objects.get_or_create(name=sname)
                ts_statuses[sname] = st

            # Clients & Projects & Tickets & Tasks
            c1, _ = ClientMaster.objects.get_or_create(
                client_code="CL-001",
                defaults={"client_name": "Tata Autocomp Systems", "contact_person": "Anil Deshpande", "contact_email": "anil@tataautocomp.example.com"},
            )
            c2, _ = ClientMaster.objects.get_or_create(
                client_code="CL-002",
                defaults={"client_name": "Bajaj Auto Manufacturing", "contact_person": "Meena Nair", "contact_email": "meena@bajaj.example.com"},
            )
            c3, _ = ClientMaster.objects.get_or_create(
                client_code="CL-INT",
                defaults={"client_name": "Shende Industries Internal", "contact_person": "Ritesh Shende", "contact_email": "admin@shendeindustries.com"},
            )

            pr1, _ = ProjectMaster.objects.get_or_create(
                zoho_crm_code="PROJ-PLC-2026",
                defaults={
                    "project_name": "Chakan Line-4 PLC Automation",
                    "client": c1,
                    "status": p_statuses["In Progress"],
                    "start_date": datetime.date(2026, 1, 1),
                    "end_date": datetime.date(2026, 12, 31),
                    "billable_hours": 1200 * 60,
                    "description": "End-to-end robotics conveyor integration and SCADA telemetry",
                },
            )
            pr2, _ = ProjectMaster.objects.get_or_create(
                zoho_crm_code="PROJ-PKG-2026",
                defaults={
                    "project_name": "Smart Warehouse Packaging Suite",
                    "client": c2,
                    "status": p_statuses["In Progress"],
                    "start_date": datetime.date(2026, 2, 1),
                    "end_date": datetime.date(2026, 11, 30),
                    "billable_hours": 800 * 60,
                    "description": "Automated palletizing & dispatch tracker",
                },
            )
            pr_int, _ = ProjectMaster.objects.get_or_create(
                zoho_crm_code="PROJ-INT-2026",
                defaults={
                    "project_name": "Internal R&D & Upskilling",
                    "client": c3,
                    "status": p_statuses["In Progress"],
                    "billable_hours": 0,
                    "description": "Internal training, statutory meetings, and company holidays",
                },
            )

            ProjectManagerAssignment.objects.get_or_create(
                project=pr1, manager=emps["SH-003"][0], defaults={"assigned_by": emps["SH-001"][0], "is_active": True}
            )
            ProjectManagerAssignment.objects.get_or_create(
                project=pr2, manager=emps["SH-003"][0], defaults={"assigned_by": emps["SH-001"][0], "is_active": True}
            )

            tk1, _ = TicketMaster.objects.get_or_create(
                zoho_crm_code="TKT-PLC-101",
                defaults={
                    "ticket_name": "SCADA Ignition Gateway Integration",
                    "project": pr1,
                    "status": t_statuses["In Progress"],
                    "estimated_hours": 300 * 60,
                    "approved_hours": 280 * 60,
                    "billable_hours": 240 * 60,
                    "description": "OPC-UA tag binding and real-time alert pipeline",
                },
            )
            tk2, _ = TicketMaster.objects.get_or_create(
                zoho_crm_code="TKT-PKG-201",
                defaults={
                    "ticket_name": "Barcode & Conveyor PLC Sync",
                    "project": pr2,
                    "status": t_statuses["Open"],
                    "estimated_hours": 200 * 60,
                    "approved_hours": 180 * 60,
                    "billable_hours": 160 * 60,
                    "description": "High-speed vision scanner integration",
                },
            )
            tk_int, _ = TicketMaster.objects.get_or_create(
                zoho_crm_code="AIS_Internal_Billing_Ticket",
                defaults={
                    "ticket_name": "Internal General & Training Ticket",
                    "project": pr_int,
                    "status": t_statuses["Open"],
                    "estimated_hours": 500 * 60,
                    "approved_hours": 500 * 60,
                    "billable_hours": 0,
                    "description": "Non-billable internal operations & self-study",
                },
            )

            for emp_code in ("SH-004", "SH-005", "SH-006"):
                e_obj = emps[emp_code][0]
                TicketAssignment.objects.get_or_create(
                    ticket=tk1,
                    employee=e_obj,
                    defaults={"project": pr1, "client": c1, "assigned_by": emps["SH-003"][0], "billable_hours": 80 * 60, "is_active": True},
                )
                TicketAssignment.objects.get_or_create(
                    ticket=tk2,
                    employee=e_obj,
                    defaults={"project": pr2, "client": c2, "assigned_by": emps["SH-003"][0], "billable_hours": 50 * 60, "is_active": True},
                )
            TicketManagerScope.objects.get_or_create(
                ticket=tk1,
                manager=emps["SH-003"][0],
                defaults={"project": pr1, "client": c1, "assigned_by": emps["SH-001"][0], "billable_hours": 40 * 60, "is_active": True},
            )

            # Tasks
            task_objs = {}
            for tname, is_int in [
                ("Backend API & PLC Logic", False),
                ("Frontend UI Development", False),
                ("System Testing & QA", False),
                ("Client Review & Deployment", False),
                ("Self Study", True),
                ("Official Leave", True),
                ("Official Saturday Off", True),
                ("Official Sunday Off", True),
                ("Public Holiday", True),
            ]:
                t, _ = TaskMaster.objects.get_or_create(
                    task=tname, defaults={"department": depts["Engineering"], "internal_project": is_int, "is_active": True}
                )
                task_objs[tname] = t

            # Sample Daily Timesheet Entries for current week
            today = timezone.localdate()
            ws = today - datetime.timedelta(days=today.weekday())
            we = ws + datetime.timedelta(days=6)
            if not DailyTimesheetEntry.objects.exists():
                ta_vikram = TicketAssignment.objects.filter(employee=emps["SH-004"][0], ticket=tk1).first()
                DailyTimesheetEntry.objects.create(
                    employee=emps["SH-004"][0],
                    manager=emps["SH-003"][0],
                    client=c1,
                    project=pr1,
                    ticket=tk1,
                    task=task_objs["Backend API & PLC Logic"],
                    ticket_assign=ta_vikram,
                    entry_date=ws,
                    week_start_date=ws,
                    week_end_date=we,
                    total_hours=480,
                    billable_hours=480,
                    non_billable_hours=0,
                    description="SCADA gateway Modbus TCP polling service",
                    status=ts_statuses["Submitted"],
                    submitted_at=timezone.now(),
                )
                DailyTimesheetEntry.objects.create(
                    employee=emps["SH-005"][0],
                    manager=emps["SH-003"][0],
                    client=c1,
                    project=pr1,
                    ticket=tk1,
                    entry_date=ws,
                    week_start_date=ws,
                    week_end_date=we,
                    task=task_objs["Frontend UI Development"],
                    total_hours=480,
                    billable_hours=480,
                    non_billable_hours=0,
                    description="React dashboard telemetry charts",
                    status=ts_statuses["Manager_Approved"],
                    submitted_at=timezone.now(),
                )

            # Leave Types & Balances
            for lcode, lname, ldays, is_paid in [
                ("EL", "Earned Leave", 15, True),
                ("CL", "Casual Leave", 8, True),
                ("SL", "Sick Leave", 7, True),
                ("WFH", "Work From Home", 12, True),
                ("CO", "Compensatory Off", 0, True),
            ]:
                lt, _ = LeaveType.objects.get_or_create(
                    code=lcode, defaults={"name": lname, "default_days_per_year": Decimal(str(ldays)), "is_paid": is_paid}
                )
                for emp_tuple in emps.values():
                    emp_obj = emp_tuple[0]
                    LeaveBalance.objects.get_or_create(
                        employee=emp_obj,
                        leave_type=lt,
                        year=today.year,
                        defaults={"allocated_days": Decimal(str(ldays)), "remaining_days": Decimal(str(ldays))},
                    )

            # Geofences
            OfficeGeofence.objects.get_or_create(
                code="SHENDE-BANER-HQ",
                defaults={
                    "name": "Shende Industries Baner Corporate Office",
                    "latitude": Decimal("18.5590000"),
                    "longitude": Decimal("73.7868000"),
                    "radius_meters": 500,
                    "city": "Pune",
                    "state": "Maharashtra",
                    "address": "Off. No. 6, 2nd Flr, Aditi Commerce, Baner Rd",
                },
            )
            OfficeGeofence.objects.get_or_create(
                code="SHENDE-PUNE-PLANT",
                defaults={
                    "name": "Shende Industries Packaging & Logistics Hub",
                    "latitude": Decimal("18.5204303"),
                    "longitude": Decimal("73.8567437"),
                    "radius_meters": 600,
                    "city": "Pune",
                    "state": "Maharashtra",
                    "address": "Plot 42, Hinjewadi Phase 1 / Pune Plant Hub",
                },
            )

            # Holidays (2026)
            holidays_2026 = [
                ("2026-01-01", "New Year's Day", "RESTRICTED"),
                ("2026-01-14", "Makar Sankranti", "REGIONAL"),
                ("2026-01-26", "Republic Day", "NATIONAL"),
                ("2026-02-19", "Chhatrapati Shivaji Maharaj Jayanti", "REGIONAL"),
                ("2026-03-04", "Holi / Dhulivandan", "FESTIVAL"),
                ("2026-03-19", "Gudi Padwa", "REGIONAL"),
                ("2026-03-21", "Id-ul-Fitr", "FESTIVAL"),
                ("2026-04-03", "Good Friday", "FESTIVAL"),
                ("2026-04-14", "Dr. Ambedkar Jayanti", "NATIONAL"),
                ("2026-05-01", "Maharashtra Day & Labour Day", "REGIONAL"),
                ("2026-08-15", "Independence Day", "NATIONAL"),
                ("2026-09-14", "Ganesh Chaturthi", "REGIONAL"),
                ("2026-10-02", "Gandhi Jayanti", "NATIONAL"),
                ("2026-10-20", "Dussehra / Vijayadashami", "FESTIVAL"),
                ("2026-11-08", "Diwali Laxmi Pujan", "FESTIVAL"),
                ("2026-12-25", "Christmas Day", "FESTIVAL"),
            ]
            for d_str, h_name, h_type in holidays_2026:
                dt = datetime.date.fromisoformat(d_str)
                CompanyHoliday.objects.get_or_create(
                    holiday_date=dt,
                    defaults={"holiday_name": h_name, "day_of_week": dt.strftime("%A"), "holiday_type": h_type, "year": 2026},
                )

            # Announcements & Documents
            if not CompanyAnnouncement.objects.exists():
                CompanyAnnouncement.objects.create(
                    title="PatilOne HRMS & Payroll Engine v3.0 Live",
                    content="Our upgraded Django REST Framework backend and statutory payroll engine is now active across Pune Baner HQ, Chakan Plant, and Indore hubs.",
                    category="SYSTEM",
                    priority="HIGH",
                    created_by=emps["SH-001"][0],
                )
                CompanyAnnouncement.objects.create(
                    title="FY 2026-27 New Tax Regime Declarations Open",
                    content="Remember Section 87A rebate eliminates income tax up to ₹12.75 Lakhs under AY 2026-27 New Regime.",
                    category="FINANCE",
                    priority="NORMAL",
                    created_by=emps["SH-002"][0],
                )

            docs = [
                ("Employee Code of Conduct & Ethics", "HANDBOOK", "Shende_Code_of_Conduct_2026.pdf", "/docs/policies/code-of-conduct.pdf", 340),
                ("Travel & Business Expense Policy", "POLICY", "Shende_Travel_Policy_2026.pdf", "/docs/policies/travel-policy.pdf", 215),
                ("Leave & Working Hours Guidelines", "POLICY", "Shende_Leave_Guidelines.pdf", "/docs/policies/leave-guidelines.pdf", 180),
                ("Indian Statutory Benefits & PF Guide", "COMPLIANCE", "Shende_Statutory_Benefits_Guide.pdf", "/docs/policies/statutory-guide.pdf", 420),
            ]
            for title, cat, fname, furl, sz in docs:
                CompanyDocument.objects.get_or_create(
                    file_name=fname, defaults={"title": title, "category": cat, "file_url": furl, "file_size_kb": sz}
                )

            # System Settings
            default_settings = {
                "max_hours_per_day": "24",
                "max_hours_per_week": "60",
                "working_days_per_week": "6",
                "allow_overtime": "true",
                "timesheet_submission_reminder": "true",
                "email_notifications_enabled": "true",
                "approval_required": "true",
                "auto_approve_within_hours": "48",
                "pf_wage_ceiling_mode": "15000",
                "default_hra_type": "40_PERCENT",
                "default_basic_pct": "50",
                "gratuity_provision_enabled": "true",
                "default_tax_regime": "NEW",
            }
            for k, v in default_settings.items():
                SystemSetting.objects.get_or_create(setting_key=k, defaults={"setting_value": v})

            # Recruitment Jobs
            jobs_seed = [
                ("JOB-2026-001", "Senior Full-Stack Engineer", "senior-full-stack-engineer", depts["Engineering"], "Pune, Maharashtra (Baner HQ)", "FULL_TIME", 3, 7),
                ("JOB-2026-002", "Industrial PLC Automation Lead", "industrial-plc-automation-lead", depts["Industrial Automation"], "Chakan Plant, Pune", "FULL_TIME", 4, 9),
                ("JOB-2026-003", "HR Operations & Payroll Specialist", "hr-operations-payroll-specialist", depts["Human Resources"], "Pune, Maharashtra (Baner HQ)", "FULL_TIME", 2, 5),
            ]
            for jcode, jtitle, jslug, jdept, jloc, jtype, xmin, xmax in jobs_seed:
                RecruitmentJob.objects.get_or_create(
                    job_code=jcode,
                    defaults={
                        "title": jtitle,
                        "slug": jslug,
                        "department": jdept,
                        "department_name": jdept.name,
                        "location": jloc,
                        "employment_type": jtype,
                        "experience_min": xmin,
                        "experience_max": xmax,
                        "description": f"Join Shende Industries as {jtitle} working on high-precision industrial systems and enterprise software.",
                        "requirements": "Strong engineering fundamentals, problem-solving skills, and collaborative team mindset.",
                        "status": "OPEN",
                        "created_by": emps["SH-002"][0],
                    },
                )

            # Payroll Components
            comp_defs = [
                ("BASIC", "Basic Salary", "EARNING", "PERCENTAGE", None, 50, 0, True, True, True, False, 1),
                ("DA", "Dearness Allowance (DA)", "EARNING", "FIXED", None, 0, 2500, True, True, True, False, 2),
                ("HRA", "House Rent Allowance", "EARNING", "PERCENTAGE", "BASIC", 40, 0, True, False, True, False, 3),
                ("CONV", "Conveyance Allowance", "EARNING", "FIXED", None, 0, 1600, True, False, True, False, 4),
                ("MED", "Medical Allowance", "EARNING", "FIXED", None, 0, 1250, True, False, True, False, 5),
                ("WASH", "Washing Allowance", "EARNING", "FIXED", None, 0, 1000, True, False, True, False, 6),
                ("EDU", "Education Allowance", "EARNING", "FIXED", None, 0, 1000, True, False, True, False, 7),
                ("SPECIAL", "Special / Balancing Allowance", "EARNING", "FIXED", None, 0, 0, True, False, True, False, 8),
                ("EPF_EE", "Provident Fund (Employee 12%)", "DEDUCTION", "PERCENTAGE", "PF_WAGE", 12, 0, False, False, False, True, 9),
                ("ESIC_EE", "ESIC (Employee 0.75%)", "DEDUCTION", "PERCENTAGE", "GROSS", 0.75, 0, False, False, False, True, 10),
                ("PT", "Professional Tax", "DEDUCTION", "FIXED", None, 0, 200, False, False, False, True, 11),
                ("TDS", "Income Tax (TDS)", "DEDUCTION", "FIXED", None, 0, 0, False, False, False, True, 12),
            ]
            comps = {}
            for code, cname, ctype, calctype, pct_of, pct_val, def_amt, tax, pfw, esicw, stat, ord_n in comp_defs:
                c, _ = PayrollComponent.objects.get_or_create(
                    code=code,
                    defaults={
                        "name": cname,
                        "component_type": ctype,
                        "calculation_type": calctype,
                        "percentage_of": pct_of,
                        "percentage_value": Decimal(str(pct_val)),
                        "default_amount": Decimal(str(def_amt)),
                        "is_taxable": tax,
                        "is_pf_wage": pfw,
                        "is_esic_wage": esicw,
                        "is_statutory": stat,
                        "display_order": ord_n,
                    },
                )
                comps[code] = c

            # 3 Salary Structures
            structs = {}
            for scode, sname, sdesc in [
                ("STR-EXEC", "Executive / Management CTC Structure", "Standard CTC structure for Senior Management"),
                ("STR-STAFF", "Standard Engineering & Staff Structure", "PatilOne Standard Maharashtra Structure"),
                ("STR-NET", "Plant & Shop-Floor Mode A Net Guarantee", "Net take-home guaranteed wage structure"),
            ]:
                st, _ = SalaryStructure.objects.get_or_create(code=scode, defaults={"name": sname, "description": sdesc})
                structs[scode] = st
                if not st.items.exists():
                    for idx, cc in enumerate(["BASIC", "HRA", "CONV", "EPF_EE", "PT"], start=1):
                        SalaryStructureItem.objects.create(
                            structure=st,
                            component=comps[cc],
                            calculation_type=comps[cc].calculation_type,
                            value=comps[cc].percentage_value or comps[cc].default_amount,
                            display_order=idx,
                        )

            # Employee Salary Assignments
            for emp_code, (emp_obj, ann_ctc) in emps.items():
                EmployeeStatutoryProfile.objects.get_or_create(
                    employee=emp_obj,
                    defaults={
                        "pan_number": emp_obj.pan_number,
                        "uan_number": emp_obj.uan_number,
                        "bank_account_number": emp_obj.bank_account_number,
                        "bank_name": emp_obj.bank_name,
                        "ifsc_code": emp_obj.ifsc_code,
                    },
                )
                EmployeeSalaryAssignment.objects.get_or_create(
                    employee=emp_obj,
                    is_active=True,
                    defaults={
                        "structure": structs["STR-NET" if emp_obj.calculation_mode == "MODE_A_NET_TO_CTC" else "STR-STAFF"],
                        "location_policy": emp_obj.location_policy,
                        "calculation_mode": emp_obj.calculation_mode,
                        "annual_ctc": ann_ctc,
                        "net_take_home_monthly": emp_obj.net_take_home_monthly,
                        "effective_from": datetime.date(2026, 4, 1),
                    },
                )

            # Create 1 Finalized Baseline Payroll Run (October 2026) so payslips & Pilot Comparator work immediately
            if not PayrollRun.objects.filter(month=10, year=2026).exists():
                run = PayrollRun.objects.create(
                    run_code="PAY-2026-10",
                    month=10,
                    year=2026,
                    pay_period_start=datetime.date(2026, 10, 1),
                    pay_period_end=datetime.date(2026, 10, 31),
                    status="FINALIZED",
                    prepared_by=str(emps["SH-002"][0].employee_id),
                    submitted_by=str(emps["SH-002"][0].employee_id),
                    approved_by=str(emps["SH-001"][0].employee_id),
                    finalized_by=str(emps["SH-001"][0].employee_id),
                    submitted_at=timezone.now(),
                    approved_at=timezone.now(),
                    finalized_at=timezone.now(),
                )
                tot_g = tot_d = tot_n = tot_c = tot_er = 0
                for emp_obj, _ in emps.values():
                    asg = EmployeeSalaryAssignment.objects.filter(employee=emp_obj, is_active=True).first()
                    calc = calculate_employee_slip(emp_obj, asg, emp_obj.location_policy, 10, 2026)
                    e_d, d_d, er_d = calc["earnings"], calc["deductions"], calc["employerCosts"]
                    SalarySlip.objects.create(
                        payroll_run=run,
                        employee=emp_obj,
                        slip_number=f"SLIP/2026/10/{emp_obj.employee_code}",
                        month=10,
                        year=2026,
                        working_days_in_month=31,
                        days_worked=31,
                        paid_days=31,
                        annual_ctc=calc["annualCtc"],
                        monthly_ctc=calc["monthlyCtc"],
                        basic_pay=e_d.get("basic", 0),
                        da_pay=e_d.get("da", 0),
                        hra_pay=e_d.get("hra", 0),
                        conveyance_pay=e_d.get("conveyanceAllowance", 0),
                        special_allowance=e_d.get("specialAllowance", 0),
                        washing_allowance=e_d.get("washingAllowance", 0),
                        education_allowance=e_d.get("educationAllowance", 0),
                        medical_allowance=e_d.get("medicalAllowance", 0),
                        books_periodicals=e_d.get("booksPeriodicals", 0),
                        bonus_pay=er_d.get("employerBonus", 0),
                        gross_earnings=calc["grossSalary"],
                        epf_employee=d_d.get("employeePF", 0),
                        esic_employee=d_d.get("employeeESIC", 0),
                        professional_tax=d_d.get("professionalTax", 0),
                        tds_deduction=d_d.get("tds", 0),
                        total_deductions=d_d["totalDeductions"],
                        net_pay=calc["netSalary"],
                        rounded_net_pay=js_round(calc["netSalary"]),
                        epf_employer=er_d.get("employerEPF", 0),
                        eps_employer=er_d.get("employerEPS", 0),
                        esic_employer=er_d.get("employerESIC", 0),
                        gratuity_employer=er_d.get("employerGratuity", 0),
                        total_employer_contributions=er_d["totalEmployerCosts"],
                        calculation_mode=calc.get("mode", emp_obj.calculation_mode),
                        is_zero_variance_verified=True,
                        policy_snapshot_json=calc.get("policySnapshot"),
                        status="FINALIZED",
                    )
                    tot_g += calc["grossSalary"]
                    tot_d += d_d["totalDeductions"]
                    tot_n += calc["netSalary"]
                    tot_er += er_d["totalEmployerCosts"]
                    tot_c += calc["monthlyCtc"]
                run.total_employees = len(emps)
                run.total_gross_earnings = tot_g
                run.total_deductions = tot_d
                run.total_net_pay = tot_n
                run.total_employer_contributions = tot_er
                run.total_ctc = tot_c
                run.save()

            if not Notification.objects.exists():
                Notification.objects.create(
                    employee=emps["SH-004"][0],
                    title="Welcome to PatilOne HRMS",
                    message="Your timesheet & payslip self-service workspace is live on Django REST Framework + SQLite3.",
                    type="INFO",
                )

        self.stdout.write(self.style.SUCCESS("Successfully seeded SQLite3 database with Shende Industries / PatilOne data."))
