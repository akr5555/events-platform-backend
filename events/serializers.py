from django.utils import timezone
from rest_framework import serializers

from .models import Enrollment, Event


class EventSerializer(serializers.ModelSerializer):
    class Meta:
        model = Event
        fields = [
            "id",
            "title",
            "description",
            "language",
            "location",
            "starts_at",
            "ends_at",
            "capacity",
            "created_by",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["created_by"]

    def validate_starts_at(self, value):
        unchanged = self.instance and self.instance.starts_at == value
        if not unchanged and value <= timezone.now():
            raise serializers.ValidationError("Must be in the future.")
        return value

    def validate(self, attrs):
        starts_at = attrs.get("starts_at", getattr(self.instance, "starts_at", None))
        ends_at = attrs.get("ends_at", getattr(self.instance, "ends_at", None))
        if ends_at <= starts_at:
            raise serializers.ValidationError({"ends_at": "Must be after starts_at."})
        return attrs


class MyEventSerializer(EventSerializer):
    total_enrollments = serializers.IntegerField(read_only=True)
    available_seats = serializers.SerializerMethodField()

    class Meta(EventSerializer.Meta):
        fields = [*EventSerializer.Meta.fields, "total_enrollments", "available_seats"]

    def get_available_seats(self, event):
        """Null means unlimited."""
        if event.capacity is None:
            return None
        return max(0, event.capacity - event.total_enrollments)


class EnrollmentSerializer(serializers.ModelSerializer):
    event = EventSerializer(read_only=True)

    class Meta:
        model = Enrollment
        fields = ["id", "event", "status", "created_at", "updated_at"]
        read_only_fields = fields
