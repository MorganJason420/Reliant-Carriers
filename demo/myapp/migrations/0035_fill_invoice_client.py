from django.db import migrations


def fill_in(apps, schema_editor):
    """Older invoices: the trip's client, if it is still the one whose name is on the invoice."""
    for invoice in apps.get_model('myapp', 'Invoice').objects.select_related('trip__client'):
        client = invoice.trip.client
        if client and client.company_name == invoice.client_name:
            invoice.client = client
            invoice.save(update_fields=['client'])


class Migration(migrations.Migration):

    dependencies = [
        ('myapp', '0034_invoice_client'),
    ]

    operations = [
        migrations.RunPython(fill_in, migrations.RunPython.noop),
    ]
