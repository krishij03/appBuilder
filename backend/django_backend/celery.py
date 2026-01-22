"""
Celery configuration for AppBuilder.
"""

import os
from celery import Celery
from celery.schedules import crontab

# Set the default Django settings module
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'django_backend.settings')

app = Celery('appbuilder')

# Using a string here means the worker doesn't have to serialize
# the configuration object to child processes.
app.config_from_object('django.conf:settings', namespace='CELERY')

# Load task modules from all registered Django apps
app.autodiscover_tasks()

# Celery Beat schedule for periodic tasks
app.conf.beat_schedule = {
    # Clean up old runs every day at 3 AM
    'cleanup-old-runs': {
        'task': 'api.tasks.cleanup_old_runs',
        'schedule': crontab(hour=3, minute=0),
        'args': (7,),  # Keep runs for 7 days
    },
    # Clean up orphan containers every hour
    'cleanup-orphan-containers': {
        'task': 'api.tasks.cleanup_orphan_containers',
        'schedule': crontab(minute=0),  # Every hour
    },
    # Clean up expired cache every 6 hours
    'cleanup-expired-cache': {
        'task': 'api.tasks.cleanup_expired_cache',
        'schedule': crontab(hour='*/6', minute=0),
    },
    # Collect metrics every minute
    'collect-metrics': {
        'task': 'api.tasks.collect_metrics',
        'schedule': 60.0,  # Every 60 seconds
    },
}


@app.task(bind=True, ignore_result=True)
def debug_task(self):
    print(f'Request: {self.request!r}')
