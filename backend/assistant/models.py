"""Audit trail for the ODRMS Smart Assistant.

Every AI query (and the tool/intent it resolved to) is recorded here so the
HOD can review what was asked, by whom, and what was returned. Permission
parity is preserved: the assistant never returns data the caller could not
reach through the REST APIs, and this log captures the outcome for audit.
"""

from django.conf import settings
from django.db import models


class AIActionLog(models.Model):
    """One recorded assistant interaction (Module 6)."""

    class Result(models.TextChoices):
        OK = "OK", "OK"
        DENIED = "DENIED", "Denied"
        ERROR = "ERROR", "Error"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="ai_action_logs",
    )
    message = models.CharField(max_length=500)
    intent = models.CharField(max_length=64, blank=True)
    tool = models.CharField(max_length=64, blank=True)
    result = models.CharField(max_length=16, choices=Result.choices, default=Result.OK)
    result_summary = models.TextField(blank=True)
    hinglish = models.BooleanField(default=False)
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-timestamp"]
        indexes = [
            models.Index(fields=["user", "-timestamp"]),
            models.Index(fields=["intent", "-timestamp"]),
        ]

    def __str__(self):
        return f"{self.intent} by {self.user_id} at {self.timestamp}"