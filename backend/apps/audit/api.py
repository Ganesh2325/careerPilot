from __future__ import annotations

from rest_framework import generics, serializers
from rest_framework.request import Request

from .models import AuditLog


class AuditLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditLog
        fields = ["id", "action", "target_type", "target_id", "metadata", "created_at"]


class MyAuditLogView(generics.ListAPIView):
    """The signed-in user's own security and data events (data access right)."""

    serializer_class = AuditLogSerializer

    def get_queryset(self):  # type: ignore[no-untyped-def]
        request: Request = self.request
        return AuditLog.objects.filter(actor=request.user)
