from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView
from .views import (
    DepartmentListView,
    GetOTPView,
    RequestOTPView,
    VerifyOTPView,
    PasswordResetView,
    RegisterView,
    LoginView,
    GoogleConfigView,
    GoogleLoginView,
    MeView,
    NotificationListView,
    MarkNotificationReadView,
    MarkAllNotificationsReadView
)

urlpatterns = [
    path('departments/', DepartmentListView.as_view(), name='departments-list'),
    path('otp/get/', GetOTPView.as_view(), name='otp-get'),
    path('otp/status/', GetOTPView.as_view(), name='otp-status'),
    path('otp/request/', RequestOTPView.as_view(), name='otp-request'),
    path('otp/verify/', VerifyOTPView.as_view(), name='otp-verify'),
    path('password-reset/', PasswordResetView.as_view(), name='password-reset'),
    path('register/', RegisterView.as_view(), name='register'),
    path('login/', LoginView.as_view(), name='login'),
    path('refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    path('google/config/', GoogleConfigView.as_view(), name='google-config'),
    path('google/', GoogleLoginView.as_view(), name='google-login'),
    path('me/', MeView.as_view(), name='me'),
    path('notifications/', NotificationListView.as_view(), name='notifications'),
    path('notifications/mark-read/', MarkNotificationReadView.as_view(), name='notifications-mark-read'),
    path('notifications/mark-all-read/', MarkAllNotificationsReadView.as_view(), name='notifications-mark-all-read'),
]

