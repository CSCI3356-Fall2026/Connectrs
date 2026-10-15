# Event types: GROUP and DRIVER are replaced by RIDESHARE and SOCIAL-with-rides.
# Adds ride settings for social events and seats-offered on RSVPs.
# Removes the unused EventParticipant model (Rsvp covers it now).
#
# Safe on existing data: the event tables were empty when this was written.
# Run: python manage.py migrate

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('events', '0002_social_events_rsvp'),
    ]

    operations = [
        migrations.AlterField(
            model_name='event',
            name='event_type',
            field=models.CharField(choices=[('REQUEST', 'Ride Request'), ('RIDESHARE', 'Rideshare Request'), ('SOCIAL', 'Social Event')], max_length=20),
        ),
        migrations.AddField(
            model_name='event',
            name='ride_setting',
            field=models.CharField(blank=True, choices=[('NONE', 'No rides'), ('OFFERS', 'Drivers welcome: people RSVP and offer rides'), ('PROVIDED', 'Ride provided by me')], default='', max_length=20),
        ),
        migrations.AddField(
            model_name='rsvp',
            name='seats_offered',
            field=models.PositiveSmallIntegerField(default=0),
        ),
        migrations.DeleteModel(
            name='EventParticipant',
        ),
    ]
