from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView
from .passwords import confirm_reset, request_reset
from .views import CustomTokenObtainPairView, UserProfileView, logout_view

urlpatterns = [
    path('login/', CustomTokenObtainPairView.as_view(), name='login'),
    path('token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    path('logout/', logout_view, name='logout'),
    path('password-reset/', request_reset),
    path('password-reset/confirm/', confirm_reset),
    path('profile/', UserProfileView.as_view(), name='profile'),
]