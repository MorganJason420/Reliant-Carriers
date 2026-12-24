"""The owner's team page: who works here, inviting people, and removing access."""
from cities.models import Country
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.authtoken.models import Token
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .compliance import can_check
from .fuel import METRIC, UNITS
from .hours import rules_for
from .models import Invite, Membership
from .permissions import IsOwner, IsOwnerAnytime, NotInDemo


class NewInviteSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    role = serializers.ChoiceField(choices=Membership.Role.choices)


class AccessSerializer(serializers.Serializer):
    is_active = serializers.BooleanField()


def can_change(member, me):
    # Platform administrators also run Django admin, so a company can't lock them out
    return member.id != me.id and not member.user.is_superuser


def show_member(member, me):
    user = member.user
    return {
        'id': member.id,
        'name': user.get_full_name() or user.username,
        'username': user.username,
        'email': user.email,
        'role': member.role,
        'is_active': user.is_active,
        'is_me': member.id == me.id,
        'can_change': can_change(member, me),
    }


def show_invite(invite):
    return {'id': invite.id, 'name': invite.name, 'role': invite.role, 'expires_at': invite.expires_at}


@api_view(['GET'])
@permission_classes([IsOwner])
def api_team(request):
    me = request.user.membership
    members = me.company.members.select_related('user').order_by('user__first_name', 'user__username')
    return Response({
        'company': me.company.name,
        'members': [show_member(member, me) for member in members],
        'invites': [show_invite(invite) for invite in Invite.open().filter(company=me.company)],
    })


@api_view(['PATCH'])
@permission_classes([IsOwnerAnytime, NotInDemo])
def api_team_member(request, member_id):
    """Removes or restores someone's access. Their trips and logs always stay."""
    me = request.user.membership
    member = get_object_or_404(me.company.members.select_related('user'), id=member_id)
    serializer = AccessSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    if not can_change(member, me):
        return Response({'detail': "This person's access can't be changed here."}, status=400)
    with transaction.atomic():
        member.user.is_active = serializer.validated_data['is_active']
        member.user.save(update_fields=['is_active'])
        if not member.user.is_active:
            Token.objects.filter(user=member.user).delete()  # logs them out everywhere
    return Response(show_member(member, me))


@api_view(['POST'])
@permission_classes([IsOwner, NotInDemo])
def api_team_invites(request):
    serializer = NewInviteSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    invite, token = Invite.make(
        company=request.user.membership.company, created_by=request.user, **serializer.validated_data,
    )
    # The only time the token is ever shown
    return Response({**show_invite(invite), 'token': token}, status=201)


@api_view(['DELETE'])
@permission_classes([IsOwnerAnytime, NotInDemo])
def api_team_invite(request, invite_id):
    get_object_or_404(Invite.open(), id=invite_id, company=request.user.membership.company).delete()
    return Response(status=204)


@api_view(['POST'])
@permission_classes([AllowAny])
def api_check_invite(request):
    """Lets the signup page say which company an invite is for. POST keeps the token out of server logs."""
    invite = Invite.find(request.data.get('invite'))
    if not invite:
        return Response({'detail': Invite.BAD}, status=404)
    return Response({'company': invite.company.name, 'role': invite.role, 'name': invite.name})


@api_view(['GET'])
@permission_classes([AllowAny])
def api_countries(request):
    """Every country, with what the app knows about it, so the website never promises more than that."""
    countries = Country.objects.order_by('name').values_list('code', 'name', 'currency')
    return Response([
        {
            'code': code, 'name': name, 'currency': currency, 'hours_rules': rules_for(code)[0], 'can_check': can_check(code),
            'distance': UNITS.get(code, METRIC).distance, 'volume': UNITS.get(code, METRIC).volume,
        }
        for code, name, currency in countries
    ])
