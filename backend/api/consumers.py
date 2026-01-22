"""
Django Channels WebSocket consumers for real-time agent streaming.
"""

import json
import logging
from channels.generic.websocket import AsyncWebsocketConsumer
from channels.db import database_sync_to_async
from asgiref.sync import sync_to_async

logger = logging.getLogger(__name__)


class RunConsumer(AsyncWebsocketConsumer):
    """
    WebSocket consumer for real-time run updates.
    
    Provides bidirectional communication:
    - Server -> Client: Agent progress, outputs, errors
    - Client -> Server: Approvals, cancellations, follow-up requests
    """
    
    async def connect(self):
        self.run_id = self.scope['url_route']['kwargs']['run_id']
        self.room_group_name = f'run_{self.run_id}'
        
        # Join the run's channel group
        await self.channel_layer.group_add(
            self.room_group_name,
            self.channel_name
        )
        
        await self.accept()
        logger.info(f"WebSocket connected for run {self.run_id}")
        
        # Send initial state
        await self.send_run_state()
    
    async def disconnect(self, close_code):
        # Leave the run's channel group
        await self.channel_layer.group_discard(
            self.room_group_name,
            self.channel_name
        )
        logger.info(f"WebSocket disconnected for run {self.run_id}")
    
    async def receive(self, text_data):
        """Handle messages from client."""
        try:
            data = json.loads(text_data)
            action = data.get('action')
            
            if action == 'approve':
                await self.handle_approve(data)
            elif action == 'reject':
                await self.handle_reject(data)
            elif action == 'cancel':
                await self.handle_cancel(data)
            elif action == 'follow_up':
                await self.handle_follow_up(data)
            elif action == 'get_state':
                await self.send_run_state()
            else:
                await self.send(text_data=json.dumps({
                    'type': 'error',
                    'message': f'Unknown action: {action}'
                }))
        except json.JSONDecodeError:
            await self.send(text_data=json.dumps({
                'type': 'error',
                'message': 'Invalid JSON'
            }))
        except Exception as e:
            logger.exception(f"Error handling WebSocket message: {e}")
            await self.send(text_data=json.dumps({
                'type': 'error',
                'message': str(e)
            }))
    
    async def handle_approve(self, data):
        """Handle approval from client."""
        from .views import RUNS
        
        run = RUNS.get(self.run_id)
        if run and run.status == 'awaiting_review':
            run.review_decision = 'approved'
            await self.channel_layer.group_send(
                self.room_group_name,
                {
                    'type': 'run_event',
                    'node': 'qa',
                    'status': 'approved',
                    'message': 'User approved the build'
                }
            )
    
    async def handle_reject(self, data):
        """Handle rejection from client."""
        from .views import RUNS
        
        run = RUNS.get(self.run_id)
        if run and run.status == 'awaiting_review':
            run.review_decision = 'rejected'
            run.rejection_reason = data.get('reason', '')
            await self.channel_layer.group_send(
                self.room_group_name,
                {
                    'type': 'run_event',
                    'node': 'qa',
                    'status': 'rejected',
                    'message': f"User rejected: {run.rejection_reason}"
                }
            )
    
    async def handle_cancel(self, data):
        """Handle cancellation from client."""
        from .views import RUNS
        
        run = RUNS.get(self.run_id)
        if run:
            run.status = 'cancelled'
            await self.channel_layer.group_send(
                self.room_group_name,
                {
                    'type': 'run_event',
                    'node': 'run',
                    'status': 'cancelled',
                    'message': 'Run cancelled by user'
                }
            )
    
    async def handle_follow_up(self, data):
        """Handle follow-up request from client."""
        follow_up_prompt = data.get('prompt', '')
        if not follow_up_prompt:
            await self.send(text_data=json.dumps({
                'type': 'error',
                'message': 'No follow-up prompt provided'
            }))
            return
        
        # Trigger follow-up processing
        from .tasks import process_follow_up
        process_follow_up.delay(self.run_id, follow_up_prompt)
        
        await self.send(text_data=json.dumps({
            'type': 'follow_up_started',
            'message': 'Processing follow-up request'
        }))
    
    async def send_run_state(self):
        """Send current run state to client."""
        from .views import RUNS
        
        run = RUNS.get(self.run_id)
        if run:
            state = {
                'type': 'run_state',
                'run_id': self.run_id,
                'status': run.status,
                'prompt': run.prompt,
                'spec': run.spec,
                'sandbox': run.sandbox,
                'events': [
                    {
                        'time': e['time'],
                        'node': e['node'],
                        'status': e['status'],
                        'message': e.get('message')
                    }
                    for e in run.events[-50:]  # Last 50 events
                ]
            }
            await self.send(text_data=json.dumps(state))
        else:
            await self.send(text_data=json.dumps({
                'type': 'error',
                'message': 'Run not found'
            }))
    
    # Handler methods for group messages
    async def run_event(self, event):
        """Send run event to WebSocket."""
        await self.send(text_data=json.dumps({
            'type': 'event',
            'node': event['node'],
            'status': event['status'],
            'message': event.get('message'),
            'data': event.get('data'),
            'time': event.get('time')
        }))
    
    async def agent_output(self, event):
        """Send agent output to WebSocket."""
        await self.send(text_data=json.dumps({
            'type': 'agent_output',
            'agent': event['agent'],
            'output_type': event['output_type'],
            'data': event['data']
        }))
    
    async def sandbox_update(self, event):
        """Send sandbox status update to WebSocket."""
        await self.send(text_data=json.dumps({
            'type': 'sandbox_update',
            'status': event['status'],
            'frontend_url': event.get('frontend_url'),
            'backend_url': event.get('backend_url'),
            'message': event.get('message')
        }))
    
    async def run_completed(self, event):
        """Send run completion to WebSocket."""
        await self.send(text_data=json.dumps({
            'type': 'run_completed',
            'status': event['status'],
            'frontend_url': event.get('frontend_url'),
            'backend_url': event.get('backend_url')
        }))


class GlobalConsumer(AsyncWebsocketConsumer):
    """
    WebSocket consumer for global notifications (all runs).
    Useful for dashboard showing all active runs.
    """
    
    async def connect(self):
        self.room_group_name = 'global_runs'
        
        await self.channel_layer.group_add(
            self.room_group_name,
            self.channel_name
        )
        
        await self.accept()
        logger.info("Global WebSocket connected")
    
    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(
            self.room_group_name,
            self.channel_name
        )
        logger.info("Global WebSocket disconnected")
    
    async def receive(self, text_data):
        """Handle messages from client."""
        try:
            data = json.loads(text_data)
            action = data.get('action')
            
            if action == 'list_runs':
                await self.send_active_runs()
            elif action == 'subscribe':
                run_id = data.get('run_id')
                if run_id:
                    await self.channel_layer.group_add(
                        f'run_{run_id}',
                        self.channel_name
                    )
        except Exception as e:
            logger.exception(f"Error in global consumer: {e}")
    
    async def send_active_runs(self):
        """Send list of active runs."""
        from .views import RUNS
        
        runs = [
            {
                'run_id': run_id,
                'prompt': run.prompt[:100],
                'status': run.status,
                'created_at': run.created_at
            }
            for run_id, run in RUNS.items()
            if run.status in ('pending', 'running', 'awaiting_review')
        ]
        
        await self.send(text_data=json.dumps({
            'type': 'active_runs',
            'runs': runs
        }))
    
    async def new_run(self, event):
        """Notify about new run."""
        await self.send(text_data=json.dumps({
            'type': 'new_run',
            'run_id': event['run_id'],
            'prompt': event['prompt']
        }))
    
    async def run_status_change(self, event):
        """Notify about run status change."""
        await self.send(text_data=json.dumps({
            'type': 'run_status_change',
            'run_id': event['run_id'],
            'old_status': event['old_status'],
            'new_status': event['new_status']
        }))


# Utility function to send events from anywhere in the code
async def send_run_event(run_id: str, node: str, status: str, message: str = None, data: dict = None):
    """Send event to all WebSocket clients subscribed to a run."""
    from channels.layers import get_channel_layer
    import time
    
    channel_layer = get_channel_layer()
    if channel_layer:
        await channel_layer.group_send(
            f'run_{run_id}',
            {
                'type': 'run_event',
                'node': node,
                'status': status,
                'message': message,
                'data': data,
                'time': time.time()
            }
        )


def send_run_event_sync(run_id: str, node: str, status: str, message: str = None, data: dict = None):
    """Synchronous version of send_run_event for use in sync contexts."""
    import asyncio
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            asyncio.create_task(send_run_event(run_id, node, status, message, data))
        else:
            loop.run_until_complete(send_run_event(run_id, node, status, message, data))
    except RuntimeError:
        # No event loop - create new one
        asyncio.run(send_run_event(run_id, node, status, message, data))
