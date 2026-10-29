from django.db import migrations

# The starter tags students can toggle, grouped by category. These were the
# hardcoded buttons on the profile page before tags became data-driven.
# Stored lowercase (the canonical form); the UI title-cases them for display.
DEFAULT_TAGS = {
    "INTEREST": [
        "hiking", "coffee", "live music", "photography",
        "sailing", "road trips", "boston foodie", "study groups",
    ],
    "MUSIC": ["silent", "pop", "indie", "rap", "country"],
    "CONVERSATION": ["quiet", "casual", "talkative"],
}


def seed_tags(apps, schema_editor):
    Interest = apps.get_model("profiles", "Interest")
    for category, names in DEFAULT_TAGS.items():
        for name in names:
            Interest.objects.get_or_create(category=category, name=name)


def unseed_tags(apps, schema_editor):
    Interest = apps.get_model("profiles", "Interest")
    for category, names in DEFAULT_TAGS.items():
        Interest.objects.filter(category=category, name__in=names).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("profiles", "0004_profile_luggage_space_required_and_more"),
    ]

    operations = [
        migrations.RunPython(seed_tags, unseed_tags),
    ]
