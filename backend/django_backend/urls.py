"""
URL configuration for AppBuilder backend.
"""

from django.contrib import admin
from django.urls import path, include

urlpatterns = [
    # Django Admin
    path('admin/', admin.site.urls),
    
    # API routes
    path('', include('api.urls')),
]
