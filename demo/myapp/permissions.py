from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import SAFE_METHODS, BasePermission, IsAuthenticated

TRIAL_OVER = (
    'Your free trial has ended, so nothing can be added or changed. '
    'Your records are safe. The owner of the company can contact us to continue.'
)
DEMO_OVER = 'This demo has ended. Start a new one, or create an account to keep your work.'


class InCompany(IsAuthenticated):
    """
    Logged in and part of a company. Use this instead of IsAuthenticated on every page.
    Once a company's free trial has ended, it can still look at everything but not change anything.
    """
    message = 'This account is not part of a company.'
    works_after_trial = False

    def has_permission(self, request, view):
        if not (super().has_permission(request, view) and hasattr(request.user, 'membership')):
            return False
        company = request.user.membership.company
        if request.method not in SAFE_METHODS and not self.works_after_trial and not company.can_change:
            raise PermissionDenied(DEMO_OVER if company.is_demo else TRIAL_OVER)
        return True


class InCompanyAnytime(InCompany):
    """For someone's own account: passwords, email and what they have read."""
    works_after_trial = True


class IsOwner(InCompany):
    message = 'Only the owner of the company can do this.'

    def has_permission(self, request, view):
        return super().has_permission(request, view) and request.user.membership.is_owner


class IsOwnerAnytime(IsOwner):
    """Removing someone's access must always work, because it keeps the company safe."""
    works_after_trial = True


class IsOffice(InCompany):
    message = 'Only owners and dispatchers can do this.'

    def has_permission(self, request, view):
        return super().has_permission(request, view) and request.user.membership.is_office


class IsOfficeAnytime(IsOffice):
    """Helping a driver in an emergency must always work."""
    works_after_trial = True


class NotInDemo(BasePermission):
    """
    For what a demo visitor may look at but not use: accounts, invites, and official registers.
    Put it after the permission that checks the company.
    """
    message = 'This does not work in the demo. Create an account to use it.'

    def has_permission(self, request, view):
        return request.method in SAFE_METHODS or not request.user.membership.company.is_demo
