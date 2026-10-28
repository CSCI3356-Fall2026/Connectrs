# Adds tags for events, the waitlist status on RSVPs, and drops nothing.
# Safe on existing data: the event and RSVP tables were empty when this was written.
# Run: python manage.py migrate

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('events', '0003_three_types_ride_settings'),
    ]

    operations = [
        migrations.CreateModel(
            name='Tag',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=24, unique=True)),
            ],
            options={
                'ordering': ['name'],
            },
        ),
        migrations.AddField(
            model_name='event',
            name='tags',
            field=models.ManyToManyField(blank=True, related_name='events', to='events.tag'),
        ),
        migrations.AddField(
            model_name='rsvp',
            name='status',
            field=models.CharField(choices=[('GOING', 'Going'), ('WAITLIST', 'Waitlist')], default='GOING', max_length=20),
        ),
    ]
