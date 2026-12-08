from config.utils import ep
from accounts import views

auth_urlpatterns = [
    ep("login", views.auth_login),
    ep("refresh", views.auth_refresh),
    ep("refresh-token", views.auth_refresh),
    ep("logout", views.auth_logout),
    ep("change-password", views.auth_change_password),
]

employees_urlpatterns = [
    ep("departments", views.employee_departments),
    ep("managers", views.employee_managers),
    ep("manager/<str:manager_id>", views.employees_by_manager),
    ep("team/<str:manager_id>", views.employees_by_manager),
    ep("", views.employees_list_create),
    ep("<str:pk>/reactivate", views.employee_reactivate),
    ep("<str:pk>/deactivate", views.employee_deactivate),
    ep("<str:pk>", views.employee_detail),
]
