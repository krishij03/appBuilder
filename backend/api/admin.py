"""
Django Admin configuration for AppBuilder.
"""

from django.contrib import admin
from django.utils.html import format_html
from django.urls import reverse
from django.utils import timezone
from .models import Run, AgentOutput, RunEvent, LLMCache, AgentConfig


@admin.register(Run)
class RunAdmin(admin.ModelAdmin):
    """Admin interface for Run model."""
    
    list_display = [
        'short_id', 'prompt_preview', 'status_badge', 'sandbox_status',
        'auto_approve', 'storage_mode', 'created_at', 'duration'
    ]
    list_filter = ['status', 'auto_approve', 'storage_mode', 'created_at']
    search_fields = ['id', 'prompt', 'error_message']
    readonly_fields = [
        'id', 'created_at', 'updated_at', 'completed_at',
        'spec_preview', 'sandbox_info', 'event_count'
    ]
    ordering = ['-created_at']
    
    fieldsets = (
        ('Basic Info', {
            'fields': ('id', 'prompt', 'status', 'auto_approve', 'storage_mode')
        }),
        ('Generated Content', {
            'fields': ('spec_preview', 'bundle_key'),
            'classes': ('collapse',)
        }),
        ('Sandbox', {
            'fields': ('sandbox_info', 'frontend_url', 'backend_url')
        }),
        ('Error Tracking', {
            'fields': ('error_message', 'auto_fix_attempts'),
            'classes': ('collapse',)
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at', 'completed_at', 'event_count')
        }),
    )
    
    def short_id(self, obj):
        return str(obj.id)[:8] + '...'
    short_id.short_description = 'ID'
    
    def prompt_preview(self, obj):
        return obj.prompt[:50] + '...' if len(obj.prompt) > 50 else obj.prompt
    prompt_preview.short_description = 'Prompt'
    
    def status_badge(self, obj):
        colors = {
            'pending': '#fbbf24',
            'running': '#3b82f6',
            'awaiting_review': '#8b5cf6',
            'completed': '#22c55e',
            'failed': '#ef4444',
            'cancelled': '#6b7280',
        }
        color = colors.get(obj.status, '#6b7280')
        return format_html(
            '<span style="background: {}; color: white; padding: 2px 8px; '
            'border-radius: 4px; font-size: 11px;">{}</span>',
            color, obj.status.upper()
        )
    status_badge.short_description = 'Status'
    
    def sandbox_status(self, obj):
        if obj.sandbox_running:
            return format_html(
                '<span style="color: #22c55e;">● Running</span>'
            )
        return format_html(
            '<span style="color: #6b7280;">○ Stopped</span>'
        )
    sandbox_status.short_description = 'Sandbox'
    
    def duration(self, obj):
        if obj.completed_at and obj.created_at:
            delta = obj.completed_at - obj.created_at
            return f"{delta.total_seconds():.1f}s"
        return '-'
    duration.short_description = 'Duration'
    
    def spec_preview(self, obj):
        if obj.spec:
            import json
            return format_html(
                '<pre style="max-height: 200px; overflow: auto; background: #f5f5f5; padding: 10px;">{}</pre>',
                json.dumps(obj.spec, indent=2)[:1000]
            )
        return '-'
    spec_preview.short_description = 'Spec Preview'
    
    def sandbox_info(self, obj):
        if obj.sandbox_running:
            return format_html(
                '<div><strong>Frontend:</strong> <a href="{}" target="_blank">{}</a></div>'
                '<div><strong>Backend:</strong> <a href="{}" target="_blank">{}</a></div>',
                obj.frontend_url or '#', obj.frontend_url or '-',
                obj.backend_url or '#', obj.backend_url or '-'
            )
        return 'Not running'
    sandbox_info.short_description = 'Sandbox URLs'
    
    def event_count(self, obj):
        return obj.events.count()
    event_count.short_description = 'Events'
    
    actions = ['stop_sandboxes', 'restart_sandboxes', 'mark_completed', 'mark_failed']
    
    @admin.action(description='Stop selected sandboxes')
    def stop_sandboxes(self, request, queryset):
        from .services.sandbox import stop_sandbox
        import asyncio
        
        stopped = 0
        for run in queryset.filter(sandbox_running=True):
            try:
                asyncio.run(stop_sandbox(str(run.id)))
                run.sandbox_running = False
                run.save()
                stopped += 1
            except Exception as e:
                self.message_user(request, f"Failed to stop {run.id}: {e}", level='error')
        
        self.message_user(request, f"Stopped {stopped} sandbox(es)")
    
    @admin.action(description='Mark as completed')
    def mark_completed(self, request, queryset):
        queryset.update(status='completed', completed_at=timezone.now())


@admin.register(AgentOutput)
class AgentOutputAdmin(admin.ModelAdmin):
    """Admin interface for AgentOutput model."""
    
    list_display = ['short_id', 'run_link', 'agent_type', 'status_badge', 'tokens_used', 'cost_usd', 'duration']
    list_filter = ['agent_type', 'status', 'created_at']
    search_fields = ['run__id', 'message']
    readonly_fields = ['id', 'created_at', 'started_at', 'completed_at', 'output_preview']
    ordering = ['-created_at']
    
    def short_id(self, obj):
        return str(obj.id)[:8] + '...'
    short_id.short_description = 'ID'
    
    def run_link(self, obj):
        url = reverse('admin:api_run_change', args=[obj.run_id])
        return format_html('<a href="{}">{}</a>', url, str(obj.run_id)[:8])
    run_link.short_description = 'Run'
    
    def status_badge(self, obj):
        colors = {
            'pending': '#fbbf24',
            'started': '#3b82f6',
            'completed': '#22c55e',
            'failed': '#ef4444',
            'warnings': '#f59e0b',
        }
        color = colors.get(obj.status, '#6b7280')
        return format_html(
            '<span style="background: {}; color: white; padding: 2px 8px; '
            'border-radius: 4px; font-size: 11px;">{}</span>',
            color, obj.status.upper()
        )
    status_badge.short_description = 'Status'
    
    def duration(self, obj):
        if obj.duration_ms:
            return f"{obj.duration_ms}ms"
        return '-'
    duration.short_description = 'Duration'
    
    def output_preview(self, obj):
        if obj.output_data:
            import json
            return format_html(
                '<pre style="max-height: 300px; overflow: auto; background: #f5f5f5; padding: 10px;">{}</pre>',
                json.dumps(obj.output_data, indent=2)[:2000]
            )
        return '-'
    output_preview.short_description = 'Output Preview'


@admin.register(RunEvent)
class RunEventAdmin(admin.ModelAdmin):
    """Admin interface for RunEvent model."""
    
    list_display = ['short_id', 'run_link', 'node', 'status', 'message_preview', 'created_at']
    list_filter = ['node', 'status', 'created_at']
    search_fields = ['run__id', 'node', 'message']
    readonly_fields = ['id', 'created_at', 'data_preview']
    ordering = ['-created_at']
    
    def short_id(self, obj):
        return str(obj.id)[:8] + '...'
    short_id.short_description = 'ID'
    
    def run_link(self, obj):
        url = reverse('admin:api_run_change', args=[obj.run_id])
        return format_html('<a href="{}">{}</a>', url, str(obj.run_id)[:8])
    run_link.short_description = 'Run'
    
    def message_preview(self, obj):
        if obj.message:
            return obj.message[:50] + '...' if len(obj.message) > 50 else obj.message
        return '-'
    message_preview.short_description = 'Message'
    
    def data_preview(self, obj):
        if obj.data:
            import json
            return format_html(
                '<pre style="max-height: 200px; overflow: auto; background: #f5f5f5; padding: 10px;">{}</pre>',
                json.dumps(obj.data, indent=2)[:1000]
            )
        return '-'
    data_preview.short_description = 'Data'


@admin.register(LLMCache)
class LLMCacheAdmin(admin.ModelAdmin):
    """Admin interface for LLMCache model."""
    
    list_display = ['cache_key_short', 'model', 'hit_count', 'tokens_total', 'created_at', 'last_accessed']
    list_filter = ['model', 'created_at']
    search_fields = ['cache_key', 'model']
    readonly_fields = ['cache_key', 'prompt_hash', 'created_at', 'last_accessed', 'response_preview']
    ordering = ['-last_accessed']
    
    def cache_key_short(self, obj):
        return obj.cache_key[:16] + '...'
    cache_key_short.short_description = 'Cache Key'
    
    def tokens_total(self, obj):
        return obj.tokens_input + obj.tokens_output
    tokens_total.short_description = 'Total Tokens'
    
    def response_preview(self, obj):
        return format_html(
            '<pre style="max-height: 200px; overflow: auto; background: #f5f5f5; padding: 10px;">{}</pre>',
            obj.response[:1000] + ('...' if len(obj.response) > 1000 else '')
        )
    response_preview.short_description = 'Response Preview'
    
    actions = ['clear_cache']
    
    @admin.action(description='Clear selected cache entries')
    def clear_cache(self, request, queryset):
        count = queryset.count()
        queryset.delete()
        self.message_user(request, f"Cleared {count} cache entries")


@admin.register(AgentConfig)
class AgentConfigAdmin(admin.ModelAdmin):
    """Admin interface for AgentConfig model."""
    
    list_display = ['agent_name', 'model', 'temperature', 'is_active', 'updated_at']
    list_filter = ['is_active', 'model']
    search_fields = ['agent_name', 'model', 'description']
    list_editable = ['model', 'temperature', 'is_active']
    ordering = ['agent_name']
    
    fieldsets = (
        ('Agent Configuration', {
            'fields': ('agent_name', 'model', 'temperature', 'is_active')
        }),
        ('Description', {
            'fields': ('description',),
            'classes': ('collapse',)
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )
    readonly_fields = ['created_at', 'updated_at']
