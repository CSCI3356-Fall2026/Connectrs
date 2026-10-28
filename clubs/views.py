import os

from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404
from django.shortcuts import render, redirect, get_object_or_404

from .forms import ClubRequestForm
from .models import ClubRequest


@login_required(login_url="account_login")
def request_club(request):
    # Only verified BC students can request a club
    if not request.user.email.lower().endswith("@bc.edu"):
        raise PermissionDenied

    if request.method == "POST":
        form = ClubRequestForm(request.POST, request.FILES)
        if form.is_valid():
            club_request = form.save(commit=False)
            club_request.requester = request.user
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
