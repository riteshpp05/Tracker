import csv
import io
from django.http import HttpResponse
from django.utils import timezone
from openpyxl import Workbook
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from config.permissions import IsAdminOrManager, _role
from config.utils import iso_date, minutes_to_hhmm
from accounts.models import Employee
from projects.models import ClientMaster, ProjectMaster, TicketMaster, TaskMaster
from timesheets.models import DailyTimesheetEntry


@api_view(["GET"])
@permission_classes([IsAdminOrManager])
def export_all_workbook(request):
    wb = Workbook()
    ws = wb.active
    ws.title = "Employees"
    ws.append(["Code", "Name", "Email", "Role", "Department", "Designation", "Active"])
    for e in Employee.objects.select_related("role", "department").all():
        ws.append([e.employee_code, e.full_name, e.email, e.role.name if e.role else "", e.department.name if e.department else "", e.designation or "", e.is_active])

    ws_p = wb.create_sheet("Projects")
    ws_p.append(["Name", "Code", "Client", "Status", "Budget"])
    for p in ProjectMaster.objects.select_related("client", "status").all():
        ws_p.append([p.project_name, p.zoho_crm_code or "", p.client.client_name if p.client else "", p.status.name if p.status else "", minutes_to_hhmm(p.billable_hours)])

    ws_t = wb.create_sheet("Timesheets")
    ws_t.append(["Date", "Employee", "Project", "Ticket", "Total", "Billable", "Status"])
    for ts in DailyTimesheetEntry.objects.select_related("employee", "project", "ticket", "status").all()[:500]:
        ws_t.append([iso_date(ts.entry_date), ts.employee.full_name, ts.project.project_name if ts.project else "", ts.ticket.ticket_name if ts.ticket else "", minutes_to_hhmm(ts.total_hours), minutes_to_hhmm(ts.billable_hours), ts.status.name])

    buf = io.BytesIO()
    wb.save(buf)
    resp = HttpResponse(
        buf.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    resp["Content-Disposition"] = f'attachment; filename="Shende_Full_Export_{timezone.localdate().isoformat()}.xlsx"'
    return resp


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def export_by_type(request, export_type):
    t = export_type.lower().strip()
    buf = io.StringIO()
    writer = csv.writer(buf)

    if t in ("employees", "employee"):
        writer.writerow(["Employee Code", "Name", "Email", "Role", "Department", "Designation", "Status"])
        for e in Employee.objects.select_related("role", "department").all():
            writer.writerow([e.employee_code, e.full_name, e.email, e.role.name if e.role else "", e.department.name if e.department else "", e.designation or "", "Active" if e.is_active else "Inactive"])
    elif t in ("clients", "client"):
        writer.writerow(["Client Code", "Client Name", "Contact Person", "Email", "Phone", "Active"])
        for c in ClientMaster.objects.all():
            writer.writerow([c.client_code, c.client_name, c.contact_person or "", c.contact_email or "", c.contact_phone or "", c.is_active])
    elif t in ("projects", "project"):
        writer.writerow(["Project Name", "Code", "Client", "Status", "Billable Budget"])
        for p in ProjectMaster.objects.select_related("client", "status").all():
            writer.writerow([p.project_name, p.zoho_crm_code or "", p.client.client_name if p.client else "", p.status.name if p.status else "", minutes_to_hhmm(p.billable_hours)])
    elif t in ("tickets", "ticket"):
        writer.writerow(["Ticket Name", "Code", "Project", "Status", "Estimated", "Approved", "Billable"])
        for tk in TicketMaster.objects.select_related("project", "status").all():
            writer.writerow([tk.ticket_name, tk.zoho_crm_code or "", tk.project.project_name if tk.project else "", tk.status.name if tk.status else "", minutes_to_hhmm(tk.estimated_hours), minutes_to_hhmm(tk.approved_hours), minutes_to_hhmm(tk.billable_hours)])
    elif t in ("tasks", "task"):
        writer.writerow(["Task", "Department", "Internal", "Active"])
        for tsk in TaskMaster.objects.select_related("department").all():
            writer.writerow([tsk.task, tsk.department.name if tsk.department else "", tsk.internal_project, tsk.is_active])
    elif t in ("timesheets", "timesheet"):
        writer.writerow(["Date", "Employee", "Project", "Ticket", "Task", "Total", "Billable", "Status"])
        qs = DailyTimesheetEntry.objects.select_related("employee", "project", "ticket", "task", "status").all()
        if _role(request) == "EMPLOYEE":
            qs = qs.filter(employee_id=request.user.id)
        for ts in qs[:500]:
            writer.writerow([iso_date(ts.entry_date), ts.employee.full_name, ts.project.project_name if ts.project else "", ts.ticket.ticket_name if ts.ticket else "", ts.task.task if ts.task else "", minutes_to_hhmm(ts.total_hours), minutes_to_hhmm(ts.billable_hours), ts.status.name])
    else:
        return Response({"error": f"Unsupported export type: {export_type}"}, status=400)

    resp = HttpResponse(buf.getvalue(), content_type="text/csv")
    resp["Content-Disposition"] = f'attachment; filename="{t}_{timezone.localdate().isoformat()}.csv"'
    return resp
