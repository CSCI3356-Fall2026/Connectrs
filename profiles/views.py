from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_safe

from connections.models import ConnectionRequest
from safety.models import Block
from .models import Profile


@login_required(login_url="account_login")
@require_safe
def student_profile(request, user_id):
    student = get_object_or_404(get_user_model(), pk=user_id, is_active=True)
    if Block.objects.filter(blocker=student, blocked=request.user).exists():
        raise Http404
    profile = Profile.objects.filter(user=student).first()
    connection = ConnectionRequest.between(request.user, student).first()
    return render(request, "profiles/student_profile.html", {
        "student": student,
        "student_profile": profile,
        "connection": connection,
        "i_blocked": Block.objects.filter(blocker=request.user, blocked=student).exists(),
    })


@login_required(login_url="account_login")
@require_safe
def student_photo(request, user_id):
    profile = get_object_or_404(Profile, user_id=user_id, user__is_active=True)
    if Block.objects.filter(blocker_id=user_id, blocked=request.user).exists():
        raise Http404
    if not profile.photo:
        raise Http404("This student has no profile photo.")
    try:
        response = FileResponse(profile.photo.open("rb"))
    except FileNotFoundError:
        raise Http404("This student has no profile photo.")
    response["Cache-Control"] = "private, no-store"
    return response
