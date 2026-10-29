from django.db import migrations
from django.db.models import Q


def lowercase_names(apps, schema_editor):
    """Normalize any existing tag names to lowercase (the canonical form).
    Merges a title-cased tag into its lowercase twin if both somehow exist."""
    Interest = apps.get_model("profiles", "Interest")
    for tag in Interest.objects.all():
        lowered = " ".join(tag.name.lower().split())
        if lowered == tag.name:
            continue
        twin = Interest.objects.filter(category=tag.category, name=lowered).exclude(pk=tag.pk).first()
        if twin:
            # Move any profiles off the duplicate, then drop it.
            for profile in tag.profiles.all():
                profile.interests.add(twin)
                profile.interests.remove(tag)
            tag.delete()
        else:
            tag.name = lowered
            tag.save(update_fields=["name"])


def noop(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("profiles", "0005_seed_default_tags"),
    ]

    operations = [
        migrations.RunPython(lowercase_names, noop),
    ]
