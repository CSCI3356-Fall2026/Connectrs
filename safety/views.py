from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from connections.views import person, safe_next

from .actions import block_user
from .forms import ReportForm
from .models import Block, Report

User = get_user_model()


def _other(request, user_id):
    other = get_object_or_404(User, pk=user_id)
    if other == request.user:
        raise Http404
    return other


@login_required
@require_POST
def block(request, user_id):
    other = _other(request, user_id)
    block_user(request.user, other)
    messages.success(request, f"You blocked {person(other)['name']}. They won't be told.")
    return redirect(safe_next(request, reverse("blocked_list")))


@login_required
@require_POST
def unblock(request, user_id):
    other = _other(request, user_id)
    Block.objects.filter(blocker=request.user, blocked=other).delete()
    messages.success(request, f"You unblocked {person(other)['name']}.")
    return redirect(safe_next(request, reverse("blocked_list")))


@login_required
def blocked_list(request):
    blocks = Block.objects.filter(blocker=request.user).select_related("blocked__profile")
    return render(request, "safety/blocked.html", {
        "blocked": [{"person": person(b.blocked), "since": b.created_at} for b in blocks],
    })


@login_required
def report(request, user_id):
    other = _other(request, user_id)
    # Someone who blocked you can't be reported through their (hidden) profile,
    # but people you blocked still can: that's often why you blocked them.
    if Block.objects.filter(blocker=other, blocked=request.user).exists():
        raise Http404

    form = ReportForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        report = form.save(commit=False)
        report.reporter = request.user
        report.reported = other
        report.save()
        if form.cleaned_data["also_block"]:
            block_user(request.user, other)
        messages.success(request, "Thanks for letting us know. An admin will review your report.")
        if form.cleaned_data["also_block"]:
            return redirect("blocked_list")
        return redirect("student_profile", user_id=other.id)

    return render(request, "safety/report.html", {
        "form": form,
        "other": person(other),
        "already_blocked": Block.objects.filter(blocker=request.user, blocked=other).exists(),
    })