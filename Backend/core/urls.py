from django.urls import include
from config.utils import ep
from core import views

settings_urlpatterns = [
    ep("", views.settings_root),
    ep("setting", views.update_single_setting),
    ep("working-hours-policy", views.working_hours_policy),
]

audit_urlpatterns = [
    ep("", views.audit_list),
    ep("export", views.audit_export),
    ep("<str:pk>", views.audit_detail),
]

notifications_urlpatterns = [
    ep("", views.notifications_list),
    ep("unread-count", views.notifications_unread_count),
    ep("read-all", views.notifications_mark_all_read),
    ep("send", views.notification_send),
    ep("<str:pk>/read", views.notification_mark_read),
    ep("<str:pk>", views.notification_delete),
]

email_urlpatterns = [
    ep("health", views.email_health),
    ep("verify-connection", views.email_verify),
]
