from rest_framework.permissions import BasePermission

from .models import Role


class HasRole(BasePermission):
    """Allows verified users with one of `roles`.

    The role is read from the database rather than from the token, so a change
    takes effect immediately.
    """

    roles = tuple(Role.values)
    message = "Your role is not allowed to do this."

    def has_permission(self, request, view):
        profile = getattr(request.user, "profile", None)
        return bool(profile and profile.is_verified and profile.role in self.roles)


class IsSeeker(HasRole):
    roles = (Role.SEEKER,)
    message = "Only seekers can do this."


class IsFacilitator(HasRole):
    roles = (Role.FACILITATOR,)
    message = "Only facilitators can do this."
