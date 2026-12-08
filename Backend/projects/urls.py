from config.utils import ep
from projects import views_core, views_assignments

clients_urlpatterns = [
    ep("", views_core.clients_list_create),
    ep("<str:pk>/reactivate", views_core.client_reactivate),
    ep("<str:pk>", views_core.client_detail),
]

projects_urlpatterns = [
    ep("client/<str:client_id>", views_core.projects_by_client),
    ep("", views_core.projects_list_create),
    ep("<str:pk>/reactivate", views_core.project_reactivate),
    ep("<str:pk>", views_core.project_detail),
]

tasks_urlpatterns = [
    ep("departments", views_core.tasks_departments),
    ep("by-department-and-project", views_core.tasks_by_department),
    ep("by-departmentId", views_core.tasks_by_department),
    ep("by-department", views_core.tasks_by_department),
    ep("", views_core.tasks_list_create),
    ep("<str:pk>/reactivate", views_core.task_reactivate),
    ep("<str:pk>", views_core.task_detail),
]

tickets_urlpatterns = [
    ep("statuses", views_core.ticket_statuses),
    ep("manager/projects-tickets", views_core.manager_projects_tickets),
    ep("manager/export", views_core.manager_tickets_export),
    ep("hours-requests", views_core.ticket_hours_requests),
    ep("hours-requests/<str:request_id>/approve", views_core.ticket_hours_request_approve),
    ep("hours-requests/<str:request_id>/reject", views_core.ticket_hours_request_reject),
    ep("project/<str:project_id>", views_core.tickets_by_project),
    ep("", views_core.tickets_list_create),
    ep("<str:pk>/budget-info", views_core.ticket_budget_info),
    ep("<str:pk>/reactivate", views_core.ticket_reactivate),
    ep("<str:pk>", views_core.ticket_detail),
]

project_assignments_urlpatterns = [
    ep("all-with-tickets", views_assignments.project_assignments_all_with_tickets),
    ep("all-with-activities", views_assignments.project_assignments_all_with_tickets),
    ep("assign-managers", views_assignments.assign_managers_to_project),
    ep("assign-tickets", views_assignments.assign_tickets_under_project),
    ep("project/<str:pk>", views_assignments.project_assignment_by_id),
    ep("project/<str:project_id>/manager/<str:manager_id>/tickets", views_assignments.project_manager_tickets),
    ep("ticket/<str:ticket_id>/manager/<str:manager_id>", views_assignments.delete_ticket_manager_assignment),
    ep("project/<str:project_id>/manager/<str:manager_id>", views_assignments.delete_project_manager_assignment),
    ep("manager/<str:manager_id>/projects", views_assignments.manager_assigned_projects),
    ep("manager/<str:manager_id>/projects-with-tickets", views_assignments.manager_projects_with_tickets),
    ep("manager/<str:manager_id>/with-activities", views_assignments.manager_projects_with_tickets),
    ep("manager/<str:manager_id>", views_assignments.manager_assigned_projects),
    ep("employee/<str:employee_id>/projects", views_assignments.employee_assigned_projects),
    ep("<str:pk>", views_assignments.project_assignment_by_id),
]

admin_project_assignments_urlpatterns = [
    ep("projects", views_assignments.admin_pa_projects),
    ep("tickets/project/<str:project_id>", views_core.tickets_by_project),
    ep("assign-projects", views_assignments.assign_managers_to_project),
    ep("assign-tickets", views_assignments.assign_tickets_under_project),
    ep("assignments", views_assignments.admin_pa_all_assignments),
    ep("project/<str:project_id>/manager/<str:manager_id>", views_assignments.delete_project_manager_assignment),
    ep("assignment/<str:pk>", views_assignments.project_assignment_by_id),
    ep("manager/<str:manager_id>/assignments", views_assignments.admin_pa_manager_assignments),
]

ticket_assignments_urlpatterns = [
    ep("all-assignees", views_assignments.ticket_assignments_all_assignees),
    ep("assignees", views_assignments.ticket_assignments_for_manager),
    ep("ticket/<str:ticket_id>/managers", views_assignments.ticket_managers_list),
    ep("manager-scope/<str:scope_id>", views_assignments.ticket_manager_scope_item),
    ep("assign-employee", views_assignments.assign_ticket_to_employee),
    ep("<str:pk>", views_assignments.ticket_assignment_item),
]

manager_ticket_assignments_urlpatterns = [
    ep("ticket/<str:ticket_id>/managers", views_assignments.ticket_managers_list),
    ep("scope/<str:scope_id>", views_assignments.ticket_manager_scope_item),
    ep("<str:manager_id>/projects-with-tickets", views_assignments.manager_projects_with_tickets),
    ep("<str:manager_id>/employees", views_assignments.manager_team_employees),
    ep("assign", views_assignments.assign_ticket_to_employee),
    ep("ticket/<str:ticket_id>/assignments", views_assignments.ticket_assignments_by_ticket),
    ep("assignments/<str:pk>", views_assignments.ticket_assignment_item),
]
