from django.conf import settings
from django.conf.urls.static import static
from django.urls import include, path, re_path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from config.utils import ep
from core.views import health_check
from core.urls import (
    settings_urlpatterns,
    audit_urlpatterns,
    notifications_urlpatterns,
    email_urlpatterns,
)
from accounts.urls import auth_urlpatterns, employees_urlpatterns
from projects.urls import (
    clients_urlpatterns,
    projects_urlpatterns,
    tasks_urlpatterns,
    tickets_urlpatterns,
    project_assignments_urlpatterns,
    admin_project_assignments_urlpatterns,
    ticket_assignments_urlpatterns,
    manager_ticket_assignments_urlpatterns,
)
from timesheets.urls import (
    timesheet_entries_urlpatterns,
    dashboard_urlpatterns,
    reports_urlpatterns,
    timesheet_report_urlpatterns,
    export_urlpatterns,
)
from workforce.urls import (
    leaves_urlpatterns,
    travel_urlpatterns,
    expenses_urlpatterns,
    attendance_urlpatterns,
    enterprise_urlpatterns,
)
from recruitment.urls import public_urlpatterns, recruitment_urlpatterns
from payroll.urls import payroll_urlpatterns


def mount(prefix: str, url_list):
    root_views = [
        p.callback
        for p in url_list
        if getattr(getattr(p, "pattern", None), "regex", None) and p.pattern.regex.pattern == "^$"
    ]
    entries = [path(f"{prefix}/", include(url_list))]
    if root_views:
        entries.insert(0, ep(prefix, root_views[0]))
    return entries


api_routes = [ep("health", health_check)]
for _prefix, _urls in [
    ("auth", auth_urlpatterns),
    ("employees", employees_urlpatterns),
    ("clients", clients_urlpatterns),
    ("projects", projects_urlpatterns),
    ("tasks", tasks_urlpatterns),
    ("tickets", tickets_urlpatterns),
    ("project-assignments", project_assignments_urlpatterns),
    ("admin-project-assignments", admin_project_assignments_urlpatterns),
    ("ticket-assignments", ticket_assignments_urlpatterns),
    ("manager-ticket-assignments", manager_ticket_assignments_urlpatterns),
    ("timesheet-entries", timesheet_entries_urlpatterns),
    ("dashboard", dashboard_urlpatterns),
    ("reports", reports_urlpatterns),
    ("timesheet-report", timesheet_report_urlpatterns),
    ("export", export_urlpatterns),
    ("leaves", leaves_urlpatterns),
    ("travel", travel_urlpatterns),
    ("expenses", expenses_urlpatterns),
    ("attendance", attendance_urlpatterns),
    ("enterprise", enterprise_urlpatterns),
    ("public", public_urlpatterns),
    ("recruitment", recruitment_urlpatterns),
    ("payroll", payroll_urlpatterns),
    ("settings", settings_urlpatterns),
    ("audit", audit_urlpatterns),
    ("notifications", notifications_urlpatterns),
    ("email", email_urlpatterns),
]:
    api_routes.extend(mount(_prefix, _urls))

urlpatterns = [
    ep("health", health_check),
    ep("api/schema", SpectacularAPIView.as_view(), name="schema"),
    ep("api/docs", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("api/v1/", include(api_routes)),
    path("api/", include(api_routes)),
    *mount("email", email_urlpatterns),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
