import os

from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import render, redirect, get_object_or_404
from django.views.decorators.http import require_POST

from .forms import ClubRequestForm
from .models import Club, ClubMembership, ClubRequest


@login_required(login_url="account_login")
def request_club(request):
    # Only verified BC students can request a club
    if not request.user.email.lower().endswith("@bc.edu"):
        raise PermissionDenied

    if request.method == "POST":
        form = ClubRequestForm(request.POST, request.FILES)
        if form.is_valid():
            with transaction.atomic():
                # The club exists from the start, as pending. Admin approval makes it active.
                club = Club.objects.create(name=form.cleaned_data["club_name"], status=Club.PENDING)
                club.managers.add(request.user)
                club_request = form.save(commit=False)
                club_request.requester = request.user
                club_request.club = club
                club_request.save()
            return redirect("club_request_sent")
    else:
        form = ClubRequestForm()

    return render(request, "clubs/request.html", {"form": form})


@login_required(login_url="account_login")
def request_sent(request):
    return render(request, "clubs/sent.html")


@staff_member_required
def club_document(request, request_id):
    club_request = get_object_or_404(ClubRequest, id=request_id)
    if not club_request.document:
        raise Http404("This document was deleted after a decision.")
    return FileResponse(
        club_request.document.open("rb"),
        as_attachment=True,
        filename=os.path.basename(club_request.document.name),
    )


@login_required(login_url="account_login")
def club_list(request):
    clubs = (
        Club.objects.filter(status=Club.ACTIVE)
        .annotate(member_count=Count("memberships", filter=Q(memberships__status=ClubMembership.MEMBER)))
        .prefetch_related("managers")
    )
    my_status = dict(ClubMembership.objects.filter(user=request.user).values_list("club_id", "status"))
    rows = [{"club": club, "my_status": my_status.get(club.id)} for club in clubs]
    return render(request, "clubs/list.html", {"rows": rows})


@login_required(login_url="account_login")
def club_detail(request, club_id):
    club = get_object_or_404(Club.objects.prefetch_related("managers"), id=club_id)
    is_manager = club.managers.filter(pk=request.user.pk).exists()
    if club.status != Club.ACTIVE and not is_manager:
        raise Http404("This club isn't available.")

    memberships = club.memberships.select_related("user")
    context = {
        "club": club,
        "is_manager": is_manager,
        "my_status": memberships.filter(user=request.user).values_list("status", flat=True).first(),
        "members": memberships.filter(status=ClubMembership.MEMBER),
        "join_requests": memberships.filter(status=ClubMembership.REQUESTED) if is_manager else [],
        "policy_choices": Club.JOIN_CHOICES,
    }
    return render(request, "clubs/detail.html", context)


@login_required(login_url="account_login")
@require_POST
def club_join(request, club_id):
    club = get_object_or_404(Club, id=club_id, status=Club.ACTIVE)
    status = ClubMembership.MEMBER if club.join_policy == Club.OPEN else ClubMembership.REQUESTED
    ClubMembership.objects.get_or_create(club=club, user=request.user, defaults={"status": status})
    return redirect("club_detail", club_id=club.id)


@login_required(login_url="account_login")
@require_POST
def club_leave(request, club_id):
    club = get_object_or_404(Club, id=club_id)
    ClubMembership.objects.filter(club=club, user=request.user).delete()
    return redirect("club_detail", club_id=club.id)


@login_required(login_url="account_login")
@require_POST
def club_manage(request, club_id):
    club = get_object_or_404(Club, id=club_id, status=Club.ACTIVE)
    if not club.managers.filter(pk=request.user.pk).exists():
        raise PermissionDenied

    action = request.POST.get("action")

    if action == "policy":
        policy = request.POST.get("join_policy")
        if policy in dict(Club.JOIN_CHOICES):
            club.join_policy = policy
            club.save(update_fields=["join_policy"])

    elif action in ("accept", "decline", "remove"):
        membership = get_object_or_404(ClubMembership, club=club, id=request.POST.get("membership_id"))
        if action == "accept" and membership.status == ClubMembership.REQUESTED:
            membership.status = ClubMembership.MEMBER
            membership.save(update_fields=["status"])
        elif action == "decline" and membership.status == ClubMembership.REQUESTED:
            membership.delete()
        elif action == "remove" and membership.status == ClubMembership.MEMBER:
            membership.delete()

    return redirect("club_detail", club_id=club.id)
