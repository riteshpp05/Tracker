from config.utils import ep
from recruitment import views

public_urlpatterns = [
    ep("company-info", views.public_company_info),
    ep("jobs", views.public_careers_jobs),
    ep("jobs/<str:pk>", views.public_careers_job_detail),
    ep("applications", views.public_careers_apply),
    ep("contact", views.public_contact),
    ep("careers/jobs", views.public_careers_jobs),
    ep("careers/jobs/<str:pk>", views.public_careers_job_detail),
    ep("careers/apply", views.public_careers_apply),
    ep("careers/track/<str:tracking_code>", views.public_track_application),
]

recruitment_urlpatterns = [
    ep("jobs", views.recruitment_jobs),
    ep("jobs/<str:pk>", views.recruitment_job_update),
    ep("applications", views.recruitment_applications),
    ep("applications/<str:pk>/stage", views.update_application_stage),
    ep("applications/<str:pk>/onboard", views.onboard_candidate),
]
