"""
URL configuration for connectrs project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import include, path
from . import views
from profiles import views as profile_views

urlpatterns = [
    path('profiles/<int:user_id>/', profile_views.student_profile, name='student_profile'),
    path('profiles/<int:user_id>/photo/', profile_views.student_photo, name='student_photo'),
    path('profile/', views.profile, name='profile'),
    path('profile/photo/', views.profile_photo, name='profile_photo'),
    path('admin/', admin.site.urls),
    path('', views.home, name='home'),
    path('accounts/', include('allauth.urls')),
    path("events/", include("events.urls")),
    path("clubs/", include("clubs.urls")),
    path("community/", include("connections.urls")),
    path("notifications/", include("notifications.urls")),
    path("marketplace/", include("marketplace.urls")),
    path("safety/", include("safety.urls")),
]
