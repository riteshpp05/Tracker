from config.utils import ep
from workforce import views

leaves_urlpatterns = [
    ep("types", views.leave_types_list),
    ep("my-balances", views.my_leave_balances),
    ep("my-requests", views.my_leave_requests),
    ep("apply", views.apply_leave),
    ep("pending-approvals", views.leave_pending_approvals),
    ep("approve/<str:pk>", views.approve_leave),
    ep("reject/<str:pk>", views.reject_leave),
]

travel_urlpatterns = [
    ep("my-requests", views.my_travel_requests),
    ep("request", views.create_travel_request),
    ep("pending-approvals", views.travel_pending_approvals),
    ep("approve/<str:pk>", views.approve_travel),
    ep("reject/<str:pk>", views.reject_travel),
]

expenses_urlpatterns = [
    ep("my-claims", views.my_expense_claims),
    ep("claim", views.create_expense_claim),
    ep("pending-approvals", views.expense_pending_approvals),
    ep("approve/<str:pk>", views.approve_expense),
    ep("reject/<str:pk>", views.reject_expense),
    ep("reimburse/<str:pk>", views.reimburse_expense),
]

attendance_urlpatterns = [
    ep("today", views.attendance_today),
    ep("check-in", views.attendance_check_in),
    ep("check-out", views.attendance_check_out),
    ep("break/start", views.attendance_break_start),
    ep("break/end", views.attendance_break_end),
    ep("my-history", views.attendance_my_history),
    ep("regularization", views.create_regularization),
    ep("regularizations", views.list_regularizations),
    ep("regularizations/<str:pk>/review", views.review_regularization),
    ep("master", views.attendance_master_register),
]

enterprise_urlpatterns = [
    ep("geofences", views.enterprise_geofences),
    ep("holidays", views.enterprise_holidays),
    ep("announcements", views.enterprise_announcements),
    ep("documents", views.enterprise_documents),
]
