from django.db import migrations


def move_everyone_into_one_company(apps, schema_editor):
    """Everything made before companies existed belongs to one company, Reliant Carriers."""
    User = apps.get_model('auth', 'User')
    Membership = apps.get_model('myapp', 'Membership')
    records = [apps.get_model('myapp', name) for name in ('Driver', 'Vehicle', 'Client', 'Trips')]
    if not User.objects.exists() and not any(model.objects.exists() for model in records):
        return  # a brand new database has nothing to move

    kenya = apps.get_model('cities', 'Country').objects.filter(code='KE').first()
    company = apps.get_model('myapp', 'Company').objects.create(name='Reliant Carriers', country=kenya)
    Membership.objects.bulk_create(
        Membership(user=user, company=company, role='owner' if user.is_staff else 'driver')
        for user in User.objects.all()
    )
    for model in records:
        model.objects.update(company=company)


class Migration(migrations.Migration):

    dependencies = [
        ('myapp', '0009_companies'),
        ('auth', '0012_alter_user_first_name_max_length'),
    ]

    operations = [
        migrations.RunPython(move_everyone_into_one_company, migrations.RunPython.noop),
    ]
