from django.db import transaction
from rest_framework import viewsets
from rest_framework.decorators import action

from accounts.permissions import HasRole, IsFacilitator

from . import services
from .models import Event
from .permissions import IsEventOwner
from .serializers import EventSerializer, MyEventSerializer


class EventViewSet(viewsets.ModelViewSet):
    """Anyone with a role can browse. Facilitators manage their own events."""

    serializer_class = EventSerializer
    lookup_value_regex = r"\d+"

    def get_permissions(self):
        permission = {
            "list": HasRole,
            "retrieve": HasRole,
            "create": IsFacilitator,
            "mine": IsFacilitator,
        }.get(self.action, IsEventOwner)
        return [permission()]

    def get_queryset(self):
        if self.action == "mine":
            mine = Event.objects.filter(created_by=self.request.user)
            return mine.with_enrollment_count().upcoming_first()
        if self.action in ("update", "partial_update"):
            return Event.objects.select_for_update()
        return Event.objects.upcoming_first()

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        return super().update(request, *args, **kwargs)

    def perform_update(self, serializer):
        services.update_event(serializer)

    def perform_destroy(self, instance):
        services.delete_event(instance)

    @action(detail=False, serializer_class=MyEventSerializer)
    def mine(self, request):
        return self.list(request)
