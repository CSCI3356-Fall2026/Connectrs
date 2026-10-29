from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from profiles.models import Profile
from profiles.forms import ProfileForm
from django.http import FileResponse, Http404
from django.db import transaction

# can be replaced with database later
POPULAR_ROUTES = [
    {"origin": "Chestnut Hill", "destination": "Logan Airport",   "price": 15, "note": "Save for spring break!"},
    {"origin": "Chestnut Hill", "destination": "South Station",   "price": 8,  "note": "22 rides / week"},
    {"origin": "Chestnut Hill", "destination": "Trader Joe's",    "price": 5,  "note": "16 rides / week"},
    {"origin": "Chestnut Hill", "destination": "Star Market",     "price": 3,  "note": "9 rides / week"},
]

#homepage steps
STEPS = [
    {"title": "Choose your route", "text": "Tell us where you're going and when."},
    {"title": "Meet your match",   "text": "See BC students who are going the same way."},
    {"title": "Share the ride",    "text": "Confirm, connect, and split cost of the trip."},
]

# for faqs page
FAQS = [
    {"q": "Who can use Connectrs?",
     "a": "<strong>Only</strong> current Boston College students with a verified @bc.edu email."},
    {"q": "How do payments work?",
     "a": "Riders split the cost of the trip with the people they share the ride with."},
    {"q": "How are students verified?",
     "a": "Every account must be confirmed with a @bc.edu email address before it can post or join a ride."},
    {"q": "What if plans change?",
     "a": "Update or cancel your ride from your profile so your match can adjust."},
    {"q": "Can I choose who rides with me?",
     "a": "Yes. You can review the students who are going your way before you confirm."},
]


def home(request):
    if request.user.is_authenticated and not Profile.objects.filter(user=request.user).exists():
        return redirect('profile')
    return render(request, "home.html", {
        "routes": POPULAR_ROUTES,
        "steps": STEPS,
        "faqs": FAQS,
        "show_landing": not request.user.is_authenticated,
    })


@login_required(login_url='account_login')
def profile(request):
    student_profile = Profile.objects.filter(user=request.user).first()
    form = ProfileForm(
        request.POST if request.method == 'POST' else None,
        request.FILES if request.method == 'POST' else None,
        instance=student_profile,
    )
    old_photo = student_profile.photo.name if student_profile else ''
    if request.method == 'POST' and form.is_valid():
        first_setup = student_profile is None
        student_profile = form.save(commit=False)
        student_profile.user = request.user
        if form.cleaned_data['remove_photo']:
            student_profile.photo = ''
        student_profile.save()
        form.save_tags(student_profile)
        if old_photo and old_photo != student_profile.photo.name:
            transaction.on_commit(lambda: student_profile.photo.storage.delete(old_photo))
        return redirect('home' if first_setup else 'profile')
    return render(request, "profile.html", {
        'student_profile': student_profile,
        'form': form,
    })


@login_required(login_url='account_login')
def profile_photo(request):
    student = Profile.objects.filter(user=request.user).first()
    if not student or not student.photo:
        raise Http404
    try:
        response = FileResponse(student.photo.open('rb'))
    except FileNotFoundError:
        raise Http404
    response['Cache-Control'] = 'private, no-store'
    return response
