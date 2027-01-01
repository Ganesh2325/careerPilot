"""Agent workflows persisted as rows (docs/AGENT_ARCHITECTURE.md section 2.3). Every row is owned by one user."""

from __future__ import annotations

from django.db import models

from apps.core.models import OwnedModel

from .constants import default_enabled_agents


class MessageRole(models.TextChoices):
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"


class WorkflowStatus(models.TextChoices):
    PLANNING = "planning"
    RUNNING = "running"
    COMPLETED = "completed"
    COMPLETED_WITH_ERRORS = "completed_with_errors"
    FAILED = "failed"
    CANCELLED = "cancelled"


TERMINAL_WORKFLOW = frozenset(
    {WorkflowStatus.COMPLETED, WorkflowStatus.COMPLETED_WITH_ERRORS, WorkflowStatus.FAILED, WorkflowStatus.CANCELLED}
)


class TaskStatus(models.TextChoices):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    RETRY_SCHEDULED = "retry_scheduled"
    BLOCKED = "blocked"
    AWAITING_APPROVAL = "awaiting_approval"
    CANCELLED = "cancelled"
    SKIPPED = "skipped"


TERMINAL_TASK = frozenset({TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED, TaskStatus.SKIPPED})


class IntentSource(models.TextChoices):
    LLM = "llm"
    RULES = "rules"


class AgentConversation(OwnedModel):
    title = models.CharField(max_length=200)
    last_message_at = models.DateTimeField()

    class Meta:
        ordering = ["-last_message_at"]


class AgentWorkflow(OwnedModel):
    conversation = models.ForeignKey(
        AgentConversation, null=True, blank=True, on_delete=models.SET_NULL, related_name="workflows"
    )
    search_profile = models.ForeignKey(
        "preferences.CareerSearchProfile", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    user_message = models.TextField(max_length=4000)
    title = models.CharField(max_length=200)
    status = models.CharField(max_length=25, choices=WorkflowStatus.choices, default=WorkflowStatus.PLANNING)
    intent = models.JSONField(null=True, blank=True)
    intent_source = models.CharField(max_length=8, choices=IntentSource.choices, blank=True)
    plan = models.JSONField(default=list, blank=True)
    report = models.JSONField(null=True, blank=True)
    settings_snapshot = models.JSONField(default=dict, blank=True)
    profile_version = models.PositiveIntegerField(default=0)
    error = models.JSONField(null=True, blank=True)
    cancel_requested = models.BooleanField(default=False)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    correlation_id = models.CharField(max_length=64, blank=True)
    event_sequence = models.PositiveIntegerField(default=0)  # last sequence number handed out

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["owner", "status"])]


class AgentMessage(OwnedModel):
    conversation = models.ForeignKey(AgentConversation, on_delete=models.CASCADE, related_name="messages")
    role = models.CharField(max_length=10, choices=MessageRole.choices)
    content = models.TextField(max_length=8000)
    workflow = models.ForeignKey(AgentWorkflow, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["created_at"]


class AgentTask(OwnedModel):
    workflow = models.ForeignKey(AgentWorkflow, on_delete=models.CASCADE, related_name="tasks")
    key = models.CharField(max_length=80)
    agent_name = models.CharField(max_length=40)
    title = models.CharField(max_length=200)
    stage = models.CharField(max_length=40)
    status = models.CharField(max_length=20, choices=TaskStatus.choices, default=TaskStatus.PENDING)
    depends_on = models.JSONField(default=list, blank=True)  # task ids (strings)
    run_on_partial = models.BooleanField(default=False)
    input = models.JSONField(default=dict, blank=True)
    output = models.JSONField(null=True, blank=True)
    summary = models.CharField(max_length=500, blank=True)
    error = models.JSONField(null=True, blank=True)  # {"code", "message", "retryable"}
    attempt = models.PositiveSmallIntegerField(default=0)
    max_attempts = models.PositiveSmallIntegerField(default=3)
    idempotency_key = models.CharField(max_length=64)
    timeout_s = models.PositiveIntegerField(default=60)
    queued_at = models.DateTimeField(null=True, blank=True)  # handed to the queue, not yet started
    next_retry_at = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "created_at"]
        indexes = [models.Index(fields=["workflow", "status"]), models.Index(fields=["status", "started_at"])]
        constraints = [
            models.UniqueConstraint(fields=["workflow", "idempotency_key"], name="unique_task_idempotency_key"),
            models.UniqueConstraint(fields=["workflow", "key"], name="unique_task_key"),
        ]


class AgentExecution(OwnedModel):
    """One LLM call. The prompt itself is not stored; ``request_digest`` is its SHA-256."""

    task = models.ForeignKey(AgentTask, null=True, blank=True, on_delete=models.CASCADE, related_name="executions")
    workflow = models.ForeignKey(AgentWorkflow, null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    agent_name = models.CharField(max_length=40)
    provider = models.CharField(max_length=20)
    model = models.CharField(max_length=80)
    prompt_name = models.CharField(max_length=60)
    prompt_hash = models.CharField(max_length=64)
    is_mock = models.BooleanField(default=False)
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    latency_ms = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=20)  # succeeded | failed | rejected_by_qa
    error_code = models.CharField(max_length=40, blank=True)
    request_digest = models.CharField(max_length=64)

    class Meta:
        ordering = ["created_at"]


class AgentWorkflowEvent(OwnedModel):
    workflow = models.ForeignKey(AgentWorkflow, on_delete=models.CASCADE, related_name="events")
    sequence = models.PositiveIntegerField()
    type = models.CharField(max_length=30)
    task = models.ForeignKey(AgentTask, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    agent_name = models.CharField(max_length=40, blank=True)
    payload = models.JSONField(default=dict)

    class Meta:
        ordering = ["sequence"]
        constraints = [models.UniqueConstraint(fields=["workflow", "sequence"], name="unique_workflow_event_sequence")]


class LLMUsage(OwnedModel):
    """Cost ledger: one row per LLM call."""

    workflow = models.ForeignKey(AgentWorkflow, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    task = models.ForeignKey(AgentTask, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    agent_name = models.CharField(max_length=40)
    provider = models.CharField(max_length=20)
    model = models.CharField(max_length=80)
    is_mock = models.BooleanField(default=False)
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    estimated_cost_usd = models.DecimalField(max_digits=12, decimal_places=6, default=0)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["owner", "created_at"])]


class AgentSettings(OwnedModel):
    enabled_agents = models.JSONField(default=default_enabled_agents, blank=True)
    enabled_sources = models.JSONField(default=list, blank=True)  # empty = every available source
    max_jobs_per_run = models.PositiveSmallIntegerField(default=50)
    min_match_score = models.PositiveSmallIntegerField(default=45)
    max_shortlist = models.PositiveSmallIntegerField(default=15)
    llm_explanations_enabled = models.BooleanField(default=True)
    daily_token_budget = models.PositiveIntegerField(default=200_000)
    concurrency = models.PositiveSmallIntegerField(default=4)
    max_tailored_resumes = models.PositiveSmallIntegerField(default=3)  # 0-10; 0 turns tailoring off
    max_applications_per_workflow = models.PositiveSmallIntegerField(default=3)  # 0-10

    class Meta:
        constraints = [models.UniqueConstraint(fields=["owner"], name="one_agent_settings_per_user")]
