from django.urls import path
from django.contrib.auth import views as auth_views
from . import views

urlpatterns = [
    path('login/', auth_views.LoginView.as_view(template_name='registration/login.html'), name='login'),
    path('logout/', views.logout_view, name='logout'),

    path('', views.dashboard, name='dashboard'),

    path('patients/new/', views.patient_create, name='patient_create'),
    path('patients/<str:patient_id>/', views.patient_detail, name='patient_detail'),
    path('patients/<str:patient_id>/reports/upload/', views.report_upload, name='report_upload'),
    path('reports/<int:pk>/download/', views.report_download, name='report_download'),
    path('reports/<int:pk>/analyze/', views.report_analyze, name='report_analyze'),

    path('patients/<str:patient_id>/prescriptions/new/', views.prescription_create, name='prescription_create'),
    path('patients/<str:patient_id>/prescriptions/<int:prescription_pk>/clone/', views.prescription_clone, name='prescription_clone'),
    path('prescriptions/<int:pk>/', views.prescription_detail, name='prescription_detail'),

    path('appointments/', views.appointment_list, name='appointment_list'),
    path('appointments/book/', views.appointment_book, name='appointment_book'),
    path('appointments/<int:pk>/status/', views.appointment_update_status, name='appointment_update_status'),

    path('patients/<str:patient_id>/briefing/', views.patient_briefing, name='patient_briefing'),

    path('assistant/', views.assistant_home, name='assistant_home'),
    path('assistant/verify/', views.assistant_verify, name='assistant_verify'),
    path('assistant/chat/', views.assistant_chat, name='assistant_chat'),
    path('assistant/confirm-booking/', views.assistant_confirm_booking, name='assistant_confirm_booking'),
    path('assistant/reset/', views.assistant_reset, name='assistant_reset'),

    path('settings/ai-provider/', views.set_ai_provider, name='set_ai_provider'),
]
