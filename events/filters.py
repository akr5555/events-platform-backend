import django_filters
from django.db.models import Q
from rest_framework.filters import OrderingFilter

from .models import Event


class EventFilter(django_filters.FilterSet):
    location = django_filters.CharFilter(lookup_expr="icontains")
    language = django_filters.CharFilter(lookup_expr="iexact")
    starts_after = django_filters.IsoDateTimeFilter("starts_at", lookup_expr="gte")
    starts_before = django_filters.IsoDateTimeFilter("starts_at", lookup_expr="lte")
    q = django_filters.CharFilter(method="search")

    class Meta:
        model = Event
        fields = []

    def search(self, queryset, name, value):
        return queryset.filter(
            Q(title__icontains=value) | Q(description__icontains=value)
        )


class StableOrderingFilter(OrderingFilter):
    """Adds the id as a tie-breaker, so pages never repeat or skip rows."""

    def filter_queryset(self, request, queryset, view):
        ordering = self.get_ordering(request, queryset, view)
        return queryset.order_by(*ordering, "id") if ordering else queryset
