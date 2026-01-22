"""
Django models for AppBuilder - replaces in-memory storage with database persistence.
"""

import uuid
from django.db import models
from django.utils import timezone


class Run(models.Model):
    """Model representing a single app generation run."""
    
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        RUNNING = 'running', 'Running'
        AWAITING_REVIEW = 'awaiting_review', 'Awaiting Review'
        COMPLETED = 'completed', 'Completed'
        FAILED = 'failed', 'Failed'
        CANCELLED = 'cancelled', 'Cancelled'
    
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    prompt = models.TextField(help_text="User's original prompt")
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING
    )
    
    # Configuration
    auto_approve = models.BooleanField(default=True)
    model_overrides = models.JSONField(default=dict, blank=True)
    storage_mode = models.CharField(max_length=20, default='local')
    
    # Generated content (stored as JSON)
    spec = models.JSONField(null=True, blank=True, help_text="Product spec from PM agent")
    backend_files = models.JSONField(default=dict, blank=True)
    frontend_files = models.JSONField(default=dict, blank=True)
    database_files = models.JSONField(default=dict, blank=True)
    devops_files = models.JSONField(default=dict, blank=True)
    
    # Bundle info
    bundle_key = models.CharField(max_length=500, null=True, blank=True)
    
    # Sandbox info
    sandbox_id = models.CharField(max_length=100, null=True, blank=True)
    sandbox_running = models.BooleanField(default=False)
    frontend_url = models.URLField(max_length=200, null=True, blank=True)
    backend_url = models.URLField(max_length=200, null=True, blank=True)
    frontend_port = models.IntegerField(null=True, blank=True)
    backend_port = models.IntegerField(null=True, blank=True)
    
    # Error tracking
    error_message = models.TextField(null=True, blank=True)
    auto_fix_attempts = models.IntegerField(default=0)
    
    # Timestamps
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    
    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status']),
            models.Index(fields=['created_at']),
        ]
    
    def __str__(self):
        return f"Run {self.id} - {self.status}"
    
    def mark_completed(self):
        self.status = self.Status.COMPLETED
        self.completed_at = timezone.now()
        self.save()
    
    def mark_failed(self, error_message: str):
        self.status = self.Status.FAILED
        self.error_message = error_message
        self.completed_at = timezone.now()
        self.save()


class AgentOutput(models.Model):
    """Model storing output from each agent in a run."""
    
    class AgentType(models.TextChoices):
        PRODUCT_MANAGER = 'product_manager', 'Product Manager'
        BACKEND_DEV = 'backend_dev', 'Backend Developer'
        FRONTEND_DEV = 'frontend_dev', 'Frontend Developer'
        DATABASE_DEV = 'database_dev', 'Database Developer'
        MONITOR = 'monitor', 'Monitor'
        QA_TESTING = 'qa_testing', 'QA Testing'
        AUTO_FIXER = 'auto_fixer', 'Auto Fixer'
        DEVOPS = 'devops', 'DevOps'
    
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        STARTED = 'started', 'Started'
        COMPLETED = 'completed', 'Completed'
        FAILED = 'failed', 'Failed'
        WARNINGS = 'warnings', 'Warnings'
    
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    run = models.ForeignKey(Run, on_delete=models.CASCADE, related_name='agent_outputs')
    agent_type = models.CharField(max_length=30, choices=AgentType.choices)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    
    # Output content
    output_data = models.JSONField(null=True, blank=True)
    message = models.TextField(null=True, blank=True)
    
    # Metrics
    tokens_used = models.IntegerField(default=0)
    cost_usd = models.DecimalField(max_digits=10, decimal_places=6, default=0)
    duration_ms = models.IntegerField(default=0)
    
    # Timestamps
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    
    class Meta:
        ordering = ['created_at']
        indexes = [
            models.Index(fields=['run', 'agent_type']),
        ]
    
    def __str__(self):
        return f"{self.run_id} - {self.agent_type} ({self.status})"


class RunEvent(models.Model):
    """Model storing SSE events for a run (for replay and debugging)."""
    
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    run = models.ForeignKey(Run, on_delete=models.CASCADE, related_name='events')
    
    node = models.CharField(max_length=50)
    status = models.CharField(max_length=30)
    message = models.TextField(null=True, blank=True)
    data = models.JSONField(null=True, blank=True)
    
    created_at = models.DateTimeField(default=timezone.now)
    
    class Meta:
        ordering = ['created_at']
        indexes = [
            models.Index(fields=['run', 'created_at']),
        ]
    
    def __str__(self):
        return f"{self.run_id} - {self.node}:{self.status}"


class LLMCache(models.Model):
    """Cache for LLM responses to reduce API costs."""
    
    # Cache key is a hash of (model, prompt, temperature)
    cache_key = models.CharField(max_length=64, primary_key=True)
    
    model = models.CharField(max_length=100)
    prompt_hash = models.CharField(max_length=64)
    temperature = models.FloatField()
    
    # Cached response
    response = models.TextField()
    
    # Metrics
    tokens_input = models.IntegerField(default=0)
    tokens_output = models.IntegerField(default=0)
    
    # Cache management
    hit_count = models.IntegerField(default=0)
    created_at = models.DateTimeField(default=timezone.now)
    last_accessed = models.DateTimeField(auto_now=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    
    class Meta:
        indexes = [
            models.Index(fields=['model', 'prompt_hash']),
            models.Index(fields=['expires_at']),
        ]
    
    def __str__(self):
        return f"LLMCache {self.cache_key[:8]}... ({self.model})"
    
    def increment_hit(self):
        self.hit_count += 1
        self.save(update_fields=['hit_count', 'last_accessed'])


class AgentConfig(models.Model):
    """Configurable agent settings stored in database."""
    
    agent_name = models.CharField(max_length=50, unique=True)
    model = models.CharField(max_length=100)
    temperature = models.FloatField(default=0.7)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        ordering = ['agent_name']
    
    def __str__(self):
        return f"{self.agent_name} -> {self.model}"
