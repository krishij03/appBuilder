"""
Django app configuration for API.
"""

from django.apps import AppConfig


class ApiConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'api'
    verbose_name = 'AppBuilder API'
    
    def ready(self):
        # Import signals to register them
        from . import signals  # noqa
