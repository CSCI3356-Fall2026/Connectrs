from .views import live_counts


def live_badges(request):
    """Give every template the signed-in user's request and message counts (for the navbar)."""
    if not request.user.is_authenticated:
        return {}
    counts = live_counts(request.user)
    counts["nav_alerts"] = counts["pending_requests"] + counts["unread_messages"]
    return counts
