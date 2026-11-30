# Club demo data for Connectrs. Safe to run again: it updates the same rows.
from django.contrib.auth import get_user_model
from django.db import transaction

from clubs.models import Club, ClubMembership, ClubRequest
from profiles.models import Profile

User = get_user_model()


def demo_student(key, first, last, year, major):
    user, created = User.objects.get_or_create(
        username=f"demo_{key}",
        defaults={"first_name": first, "last_name": last, "email": f"{key}@demo.connectrs.local"},
    )
    if created:
        user.set_unusable_password()
        user.save()
    Profile.objects.update_or_create(user=user, defaults={"class_year": year, "major": major})
    return user


with transaction.atomic():
    coach = demo_student("coach", "Coach", "Diaz", 2026, "Kinesiology")
    casey = demo_student("casey", "Casey", "Nguyen", 2027, "Economics")
    liam = demo_student("liam", "Liam", "O'Brien", 2028, "Finance")
    ravi = demo_student("ravi", "Ravi", "Patel", 2027, "Computer Science")
    emma = demo_student("emma", "Emma", "Sullivan", 2028, "Nursing")
    maya = demo_student("maya", "Maya", "Rodriguez", 2029, "Political Science")

    # Active club with members and join requests to accept or decline
    hiking, _ = Club.objects.get_or_create(
        name="Demo Hiking Club",
        defaults={"status": Club.ACTIVE, "join_policy": Club.REQUEST},
    )
    hiking.status = Club.ACTIVE
    hiking.save(update_fields=["status"])
    hiking.managers.add(coach)
    for user in (casey, liam):
        ClubMembership.objects.update_or_create(
            club=hiking, user=user, defaults={"status": ClubMembership.MEMBER},
        )
    for user in (ravi, emma):
        ClubMembership.objects.update_or_create(
            club=hiking, user=user, defaults={"status": ClubMembership.REQUESTED},
        )

    # Pending club waiting for admin approval
    film, _ = Club.objects.get_or_create(
        name="Demo Film Lab",
        defaults={"status": Club.PENDING, "join_policy": Club.REQUEST},
    )
    film.status = Club.PENDING
    film.save(update_fields=["status"])
    film.managers.add(maya)
    ClubRequest.objects.get_or_create(
        club=film,
        defaults={
            "requester": maya,
            "club_name": "Demo Film Lab",
            "explanation": "Monthly screenings and discussion for film students.",
        },
    )

print("Club demo data ready:", Club.objects.filter(name__startswith="Demo ").count(), "demo clubs")
