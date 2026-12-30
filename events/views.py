from django.db import transaction
from django.utils import timezone
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from accounts.permissions import HasRole, IsFacilitator, IsSeeker

from . import services
from .filters import EventFilter, StableOrderingFilter
from .models import Enrollment, Event
from .permissions import IsEventOwner
from .serializers import EnrollmentSerializer, EventSerializer, MyEventSerializer


class EventViewSet(viewsets.ModelViewSet):
    """Anyone with a role can browse. Facilitators manage their own events."""

    serializer_class = EventSerializer
    lookup_value_regex = r"\d+"
    filter_backends = [DjangoFilterBackend, StableOrderingFilter]
    filterset_class = EventFilter
    ordering_fields = ["starts_at", "created_at", "title"]

    def get_permissions(self):
        permission = {
            "list": HasRole,
            "retrieve": HasRole,
            "create": IsFacilitator,
            "mine": IsFacilitator,
            "enroll": IsSeeker,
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

    @action(detail=True, methods=["post"])
    def enroll(self, request, pk):
        enrollment = services.enroll(request.user, pk)
        return Response(
            EnrollmentSerializer(enrollment).data, status=status.HTTP_201_CREATED
        )


class EnrollmentViewSet(viewsets.GenericViewSet):
    """A seeker's own enrollments. Other people's are reported as not found."""

    permission_classes = [IsSeeker]
    serializer_class = EnrollmentSerializer
    lookup_value_regex = r"\d+"

    def get_queryset(self):
        return Enrollment.objects.filter(
            seeker=self.request.user, status=Enrollment.Status.ENROLLED
        ).select_related("event")

    def _list(self, queryset):
        page = self.paginate_queryset(queryset)
        return self.get_paginated_response(self.get_serializer(page, many=True).data)

    @action(detail=False)
    def upcoming(self, request):
        """Events that have not ended yet, including those in progress."""
        queryset = self.get_queryset().filter(event__ends_at__gt=timezone.now())
        return self._list(queryset.order_by("event__starts_at", "id"))

    @action(detail=False)
    def past(self, request):
        queryset = self.get_queryset().filter(event__ends_at__lte=timezone.now())
        return self._list(queryset.order_by("-event__ends_at", "id"))

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk):
        enrollment = services.cancel_enrollment(request.user, pk)
        return Response(self.get_serializer(enrollment).data)
