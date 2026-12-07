from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

urlpatterns = [
    path("accounts/login/", auth_views.LoginView.as_view(), name="login"),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("accounts/forgot-password/", views.forgot_password, name="forgot-password"),
    path("accounts/activate/<uidb64>/<token>/", views.activate, name="activate"),
    path("accounts/reset/<uidb64>/<token>/", views.password_reset_confirm, name="password-reset-confirm"),

    path("manage/staff/", views.staff_list, name="staff-list"),
    path("manage/staff/new/", views.staff_create, name="staff-create"),
    path("manage/staff/<int:pk>/", views.staff_edit, name="staff-edit"),
    path("manage/staff/<int:pk>/send-email/", views.staff_send_email, name="staff-send-email"),
    path("manage/staff/<int:pk>/set-password/", views.staff_set_password, name="staff-set-password"),
    path("manage/staff/<int:pk>/delete/", views.staff_delete, name="staff-delete"),
]
