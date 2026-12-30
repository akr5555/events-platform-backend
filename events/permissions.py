from accounts.permissions import IsFacilitator


class IsEventOwner(IsFacilitator):
    message = "Only the facilitator who created this event can change it."

    def has_object_permission(self, request, view, obj):
        return obj.created_by_id == request.user.pk
