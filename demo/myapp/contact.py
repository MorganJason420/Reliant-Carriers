"""The form on the public Contact page. Each message is emailed to the office."""
import logging

from django.conf import settings
from django.core.mail import EmailMessage
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .authentication import address_of, count

logger = logging.getLogger(__name__)

HOUR = 60 * 60
MESSAGES_PER_ADDRESS = 5  # each hour


class ContactSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    company = serializers.CharField(max_length=100, required=False, allow_blank=True)
    email = serializers.EmailField(max_length=254)
    message = serializers.CharField(max_length=5000)


@api_view(['POST'])
@permission_classes([AllowAny])
def api_contact(request):
    serializer = ContactSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    if count(f'contact:{address_of(request)}', HOUR) > MESSAGES_PER_ADDRESS:
        return Response({'detail': 'You have sent several messages. Please try again in an hour.'}, status=429)
    sender = serializer.validated_data
    email = EmailMessage(
        'New message from the Reliant Carriers website',
        f"Name: {sender['name']}\nCompany: {sender.get('company') or 'Not given'}\nEmail: {sender['email']}\n\n"
        f"{sender['message']}\n",
        to=[settings.CONTACT_EMAIL],
        reply_to=[sender['email']],  # so pressing Reply answers the visitor
    )
    # Not sent in the background: the visitor must know if their message did not get through
    try:
        email.send()
    except Exception:
        logger.exception('A message from the Contact page could not be sent.')
        return Response(
            {'detail': 'We could not send your message. Please call or email us instead.'}, status=503,
        )
    return Response({'message': 'Thank you. We have your message and will reply by email.'})
