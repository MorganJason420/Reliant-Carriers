from rest_framework.permissions import IsAuthenticated


class InCompany(IsAuthenticated):
    """Logged in and part of a company. Use this instead of IsAuthenticated on every page."""
    message = 'This account is not part of a company.'

    def has_permission(self, request, view):
        return super().has_permission(request, view) and hasattr(request.user, 'membership')


class IsOwner(InCompany):
    message = 'Only the owner of the company can do this.'

    def has_permission(self, request, view):
        return super().has_permission(request, view) and request.user.membership.is_owner


class IsOffice(InCompany):
    message = 'Only owners and dispatchers can do this.'

    def has_permission(self, request, view):
        return super().has_permission(request, view) and request.user.membership.is_office
