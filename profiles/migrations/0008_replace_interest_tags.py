from django.db import migrations

# The curated interest list (stored lowercase; the UI title-cases for display).
NEW_INTERESTS = [
    "acting", "anime", "architecture", "art", "astronomy", "baking",
    "basketball", "biking", "board games", "books & reading", "camping",
    "cars", "chess", "coding", "coffee", "cooking", "crafts", "cycling",
    "dancing", "design", "drawing", "fashion", "fitness", "football",
    "gaming", "gardening", "golf", "gym & weightlifting", "hiking",
    "history", "ice skating", "languages", "makeup & beauty", "martial arts",
    "movies", "music", "nature", "painting", "photography", "politics",
    "running", "science", "shopping", "singing", "skiing & snowboarding",
    "soccer", "swimming", "technology", "traveling", "volunteering",
]


def replace_interests(apps, schema_editor):
    Interest = apps.get_model("profiles", "Interest")
    INTEREST = "INTEREST"

    # Add the new curated interests.
    for name in NEW_INTERESTS:
        Interest.objects.get_or_create(category=INTEREST, name=name)

    # Remove old interests that aren't in the new list AND aren't used by any
    # profile, so we don't strip an interest someone already picked.
    keep = set(NEW_INTERESTS)
    for tag in Interest.objects.filter(category=INTEREST).exclude(name__in=keep):
        if not tag.profiles.exists():
            tag.delete()


def noop(apps, schema_editor):
    # Non-reversible cleanup; leaving data in place is fine.
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("profiles", "0007_profile_conversation_level"),
    ]

    operations = [
        migrations.RunPython(replace_interests, noop),
    ]
