import os

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import render, redirect, get_object_or_404
from django.views.decorators.http import require_POST

from .forms import ClubDetailsForm, ClubRequestForm
from .models import Club, ClubInvite, ClubMembership, ClubRequest


@login_required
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


@login_required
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


@login_required
def club_list(request):
    query = request.GET.get("q", "").strip()
    clubs = (
        Club.objects.filter(status=Club.ACTIVE)
        .annotate(member_count=Count("memberships", filter=Q(memberships__status=ClubMembership.MEMBER)))
        .prefetch_related("managers")
    )
    if query:
        clubs = clubs.filter(name__icontains=query)
    my_status = dict(ClubMembership.objects.filter(user=request.user).values_list("club_id", "status"))
    rows = [{"club": club, "my_status": my_status.get(club.id)} for club in clubs]
    return render(request, "clubs/list.html", {"rows": rows, "query": query})


@login_required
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
        "details_form": ClubDetailsForm(instance=club) if is_manager else None,
        "pending_invites": club.invites.select_related("invited_user") if is_manager else [],
        "ambassador_count": club.managers.count(),
        "is_requester": ClubRequest.objects.filter(
            club=club, requester=request.user, status=ClubRequest.PENDING
        ).exists(),
        "policy_choices": Club.JOIN_CHOICES,
    }
    return render(request, "clubs/detail.html", context)


@login_required
@require_POST
def club_join(request, club_id):
    club = get_object_or_404(Club, id=club_id, status=Club.ACTIVE)
    status = ClubMembership.MEMBER if club.join_policy == Club.OPEN else ClubMembership.REQUESTED
    ClubMembership.objects.get_or_create(club=club, user=request.user, defaults={"status": status})
    return redirect("club_detail", club_id=club.id)


@login_required
@require_POST
def club_leave(request, club_id):
    club = get_object_or_404(Club, id=club_id)
    ClubMembership.objects.filter(club=club, user=request.user).delete()
    return redirect("club_detail", club_id=club.id)


@login_required
@require_POST
def club_withdraw(request, club_id):
    # Only the person who requested a pending club can withdraw it
    club = get_object_or_404(Club, id=club_id, status=Club.PENDING)
    club_request = get_object_or_404(
        ClubRequest,
        club=club,
        requester=request.user,
        status=ClubRequest.PENDING,
    )
    with transaction.atomic():
        # Same cleanup as denying in admin: remove the club (frees the name)
        # and the proof document, which is only kept until a decision.
        if club_request.document:
            club_request.document.delete(save=False)
        club_request.delete()
        club.delete()
    return redirect("club_list")


@login_required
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


@login_required
@require_POST
def club_invite(request, club_id):
    club = get_object_or_404(Club, id=club_id, status=Club.ACTIVE)
    if not club.managers.filter(pk=request.user.pk).exists():
        raise PermissionDenied

    email = request.POST.get("email", "").strip().lower()
    if not email.endswith("@bc.edu"):
        messages.error(request, "Invites must go to a BC email address (name@bc.edu).")
        return redirect("club_detail", club_id=club.id)

    invitee = get_user_model().objects.filter(email__iexact=email).first()
    if invitee is None:
        messages.error(request, "No Connectrs account uses that BC email yet. They need to sign in once first.")
        return redirect("club_detail", club_id=club.id)
    if club.managers.filter(pk=invitee.pk).exists():
        messages.error(request, "That person is already an ambassador.")
        return redirect("club_detail", club_id=club.id)

    _, created = ClubInvite.objects.get_or_create(
        club=club, invited_user=invitee, defaults={"invited_by": request.user},
    )
    if created:
        messages.success(request, f"Invite sent to {email}.")
    else:
        messages.error(request, f"{email} already has a pending invite.")
    return redirect("club_detail", club_id=club.id)


@login_required
@require_POST
def club_invite_respond(request, invite_id):
    # Only the invited person can answer, and only for active clubs
    invite = get_object_or_404(
        ClubInvite.objects.select_related("club"),
        id=invite_id,
        invited_user=request.user,
        club__status=Club.ACTIVE,
    )
    action = request.POST.get("action")
    if action in ("accept", "decline"):
        with transaction.atomic():
            if action == "accept":
                invite.club.managers.add(request.user)
            invite.delete()
        if action == "accept":
            messages.success(request, f"You're now an ambassador of {invite.club.name}.")
        else:
            messages.success(request, f"You declined the invite to {invite.club.name}.")
    return redirect("profile")


@login_required
@require_POST
def club_step_down(request, club_id):
    club = get_object_or_404(Club, id=club_id)
    if not club.managers.filter(pk=request.user.pk).exists():
        raise PermissionDenied

    with transaction.atomic():
        # Lock the club so two ambassadors can't both step down at the same time
        Club.objects.select_for_update().get(pk=club.pk)
        if club.managers.count() <= 1:
            messages.error(
                request,
                "You're the only ambassador. Invite another ambassador before you step down.",
            )
            return redirect("club_detail", club_id=club.id)
        club.managers.remove(request.user)

    messages.success(request, f"You stepped down as an ambassador of {club.name}.")
    return redirect("profile")


@login_required
@require_POST
def club_edit(request, club_id):
    club = get_object_or_404(Club, id=club_id)
    if not club.managers.filter(pk=request.user.pk).exists():
        raise PermissionDenied

    form = ClubDetailsForm(request.POST, request.FILES, instance=club)
    if form.is_valid():
        form.save()
        messages.success(request, "Club details saved.")
    else:
        messages.error(request, "Couldn't save: " + " ".join(
            error for errors in form.errors.values() for error in errors
        ))
    return redirect("club_detail", club_id=club.id)


@login_required
def club_photo(request, club_id):
    # Same visibility as the club page: pending clubs are only for their ambassadors
    club = get_object_or_404(Club.objects.prefetch_related("managers"), id=club_id)
    is_manager = club.managers.filter(pk=request.user.pk).exists()
    if (club.status != Club.ACTIVE and not is_manager) or not club.photo:
        raise Http404
    return FileResponse(club.photo.open("rb"))
