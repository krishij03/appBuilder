"""
URL configuration for AppBuilder API.
"""

from django.urls import path
from . import views

urlpatterns = [
    # Health check
    path('healthz', views.healthz, name='healthz'),
    
    # Model configuration
    path('models', views.get_models, name='get_models'),
    
    # App generation
    path('generate-app', views.generate_app, name='generate_app'),
    
    # Projects listing
    path('projects', views.list_projects, name='list_projects'),
    
    # Run management
    path('runs/<str:run_id>', views.get_run, name='get_run'),
    path('runs/<str:run_id>/events', views.run_events, name='run_events'),
    path('runs/<str:run_id>/review', views.review_run, name='review_run'),
    path('runs/<str:run_id>/download', views.download_run, name='download_run'),
    
    # Sandbox management
    path('runs/<str:run_id>/sandbox/start', views.sandbox_start, name='sandbox_start'),
    path('runs/<str:run_id>/sandbox/stop', views.sandbox_stop, name='sandbox_stop'),
    path('runs/<str:run_id>/sandbox/retry', views.sandbox_retry, name='sandbox_retry'),
    path('runs/<str:run_id>/sandbox/status', views.sandbox_status, name='sandbox_status'),
    path('runs/<str:run_id>/sandbox/logs', views.sandbox_logs, name='sandbox_logs'),
    path('runs/<str:run_id>/container-logs', views.container_logs, name='container_logs'),
    
    # Global sandbox controls
    path('sandbox/stop-all', views.sandbox_stop_all, name='sandbox_stop_all'),
]
