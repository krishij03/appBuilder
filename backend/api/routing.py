"""
WebSocket URL routing for Django Channels.
"""

from django.urls import re_path
from . import consumers

websocket_urlpatterns = [
    # WebSocket for individual run updates
    re_path(r'ws/runs/(?P<run_id>[^/]+)/$', consumers.RunConsumer.as_asgi()),
    
    # WebSocket for global notifications (all runs)
    re_path(r'ws/global/$', consumers.GlobalConsumer.as_asgi()),
]
