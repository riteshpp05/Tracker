from config.utils import ep
from timesheets import views_entries, views_dashboard, views_reports, views_export

timesheet_entries_urlpatterns = [
    ep("projects", views_entries.ts_projects),
    ep("projects/<str:project_id>/tickets", views_entries.ts_project_tickets),
    ep("my-tickets", views_entries.ts_my_tickets),
    ep("departments", views_entries.ts_departments),
    ep("by-date-range", views_entries.ts_by_date_range),
    ep("week-status", views_entries.ts_week_status),
    ep("submit-week", views_entries.ts_submit_week),
    ep("history", views_entries.ts_history),
    ep("pending-approvals", views_entries.ts_pending_approvals),
    ep("admin/pending-approvals", views_entries.ts_admin_pending_approvals),
    ep("approve-reject-week", views_entries.ts_approve_reject_week),
    ep("recalculate-assignment", views_entries.ts_recalculate_assignment),
    ep("recalculate-ticket/<str:ticket_id>", views_entries.ts_recalculate_ticket),
    ep("affected-entries-preview", views_entries.ts_affected_entries_preview),
    ep("", views_entries.ts_root),
    ep("<str:pk>", views_entries.ts_entry_detail),
]

dashboard_urlpatterns = [
    ep("employee", views_dashboard.employee_dashboard),
    ep("employee/stats", views_dashboard.employee_dashboard),
    ep("employee/weekly-progress", views_dashboard.employee_weekly_progress),
    ep("employee/recent-timesheets", views_dashboard.employee_recent_timesheets),
    ep("employee/project-allocations", views_dashboard.employee_project_allocations),
    ep("employee/notifications", views_dashboard.employee_notifications),
    ep("employee/monthly-summary", views_dashboard.employee_monthly_summary),
    ep("manager", views_dashboard.manager_dashboard),
    ep("admin", views_dashboard.admin_dashboard),
    ep("stats", views_dashboard.admin_dashboard),
    ep("pending-timesheets", views_dashboard.pending_timesheets),
    ep("timesheets/<str:timesheet_id>/entries", views_dashboard.timesheet_week_entries),
    ep("approve/<str:timesheet_id>", views_dashboard.dashboard_approve_timesheet),
    ep("reject/<str:timesheet_id>", views_dashboard.dashboard_reject_timesheet),
    ep("bulk-approve", views_dashboard.dashboard_bulk_approve),
    ep("bulk-reject", views_dashboard.dashboard_bulk_reject),
    ep("timesheet-history", views_dashboard.dashboard_timesheet_history),
    ep("team-count", views_dashboard.manager_team_count),
    ep("pending-approvals-count", views_dashboard.manager_pending_count),
    ep("approved-this-week-count", views_dashboard.manager_approved_week_count),
    ep("team-hours-this-week", views_dashboard.manager_team_hours_week),
    ep("team-submission-progress", views_dashboard.manager_team_submission_progress),
]

reports_urlpatterns = [
    ep("admin/overview", views_reports.reports_admin_overview),
    ep("admin-overview", views_reports.reports_admin_overview),
    ep("manager/team", views_reports.reports_manager_team),
    ep("team-report", views_reports.reports_manager_team),
    ep("employee/summary", views_reports.reports_employee_summary),
    ep("employee-summary", views_reports.reports_employee_summary),
    ep("export", views_reports.reports_export),
    ep("utilization", views_reports.reports_utilization),
]

timesheet_report_urlpatterns = [
    ep("filter-options", views_reports.ts_report_filter_options),
    ep("grouped", views_reports.ts_report_grouped),
    ep("employee-summary", views_reports.ts_report_employee_summary),
    ep("project-summary", views_reports.ts_report_project_summary),
    ep("ticket-summary", views_reports.ts_report_ticket_summary),
    ep("header-preview", views_reports.ts_report_header_preview),
    ep("employee-billable", views_reports.ts_report_employee_billable),
    ep("export", views_reports.ts_report_export),
    ep("", views_reports.ts_report_main),
]

export_urlpatterns = [
    ep("all", views_export.export_all_workbook),
    ep("<str:export_type>", views_export.export_by_type),
]
