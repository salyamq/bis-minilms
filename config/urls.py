from django.contrib.auth import views as auth_views
from django.urls import path

from attendance import views

urlpatterns = [
    path("login/", auth_views.LoginView.as_view(template_name="login.html", redirect_authenticated_user=True), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("", views.dashboard, name="dashboard"),
    path("attendance/", views.dashboard, name="attendance"),
    path("check-in/", views.check_in, name="check_in"),
    path("grades/", views.grades, name="grades"),
    path("journal/", views.journal, name="journal"),
    path("lessons/<int:lesson_id>/grades/", views.lesson_grades, name="lesson_grades"),
    path("lessons/<int:lesson_id>/check-in-window/", views.lesson_check_in, name="lesson_check_in"),
    path("lessons/<int:lesson_id>/", views.lesson_attendance, name="lesson_attendance"),
    path("lessons/<int:lesson_id>/check-in/", views.student_check_in, name="student_check_in"),
]
