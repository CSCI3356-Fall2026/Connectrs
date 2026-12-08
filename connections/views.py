from urllib.parse import urlencode

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q, OuterRef, Subquery
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from notifications.utils import mark_messages_seen

from events.models import Event, EventMessage, Rsvp
from safety.models import Block
from .feed import build_feed
from .models import ConnectionRequest, Message

User = get_user_model()
Status = ConnectionRequest.Status

TABS = [("all", "All"), ("received", "Received"), ("sent", "Sent"), ("accepted", "Accepted")]
AVATAR_COLORS = ["brown", "clay", "mint", "sand"]


def feed_items(me, limit):
    """The activity feed, with each person shaped for the templates."""
    items = build_feed(me, limit)
    for item in items:
        item["person"] = person(item["who"])
        item["ago"] = day_label(item["when"])
        item["kind_label"] = {"event": "New event", "going": "Going", "listing": "For sale"}.get(
            item["kind"], "New connection")
    return items


def unread_event_messages(user):
    return EventMessage.objects.filter(event__in=event_conversations(user)).exclude(
        author=user
    ).exclude(read_by=user)


def unread_message_count(user):
    direct = Message.objects.filter(recipient=user, read_at__isnull=True).count()
    return direct + unread_event_messages(user).count()


def live_counts(user):
    """Pending requests and unread messages for one user."""
    return {
        "pending_requests": ConnectionRequest.objects.filter(to_user=user, status=Status.PENDING).count(),
        "unread_messages": unread_message_count(user),
    }


def person(user):
    """Everything a template needs to show one student."""
    name = user.get_full_name() or user.username
    parts = name.split()
    initials = (parts[0][0] + parts[-1][0]) if len(parts) > 1 else name[:2]

    details = []
    profile = getattr(user, "profile", None)  # None if they haven't filled in their profile
    if profile:
        details.append(f"Class of {profile.class_year}")
        if profile.major:
            majors = profile.major + (f" & {profile.second_major}" if profile.second_major else "")
            details.append(majors)

    return {
        "id": user.id,
        "name": name,
        "first": user.first_name or name,
        "initials": initials.upper(),
        "color": AVATAR_COLORS[user.id % len(AVATAR_COLORS)],
        "details": " · ".join(details),
    }


def day_label(dt):
    """'Today', 'Yesterday', '3 days ago', or 'Oct 12'."""
    days = (timezone.localdate() - timezone.localtime(dt).date()).days
    if days <= 0:
        return "Today"
    if days == 1:
        return "Yesterday"
    if days < 7:
        return f"{days} days ago"
    return short_date(dt)


def short_date(dt):
    local = timezone.localtime(dt)
    return f"{local:%b} {local.day}"


def clock(dt):
    # Built by hand because "%-I" doesn't work on Windows
    local = timezone.localtime(dt)
    return f"{local.hour % 12 or 12}:{local.minute:02d} {'AM' if local.hour < 12 else 'PM'}"


def search_filter(prefix, q):
    """Match every word against first/last name, or a class year like 2027 or 27."""
    condition = Q()
    for word in q.split():
        match = (
            Q(**{f"{prefix}first_name__icontains": word})
            | Q(**{f"{prefix}last_name__icontains": word})
            | Q(**{f"{prefix}username__icontains": word})
        )
        if word.isdigit():
            year = int(word) + 2000 if len(word) == 2 else int(word)
            match |= Q(**{f"{prefix}profile__class_year": year})
        condition &= match
    return condition


def safe_next(request, fallback):
    nxt = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}):
        return nxt
    return fallback


# ---------- Queries shared by both pages ----------

def request_lists(me):
    base = ConnectionRequest.objects.select_related("from_user__profile", "to_user__profile")
    return {
        "received": base.filter(to_user=me, status=Status.PENDING),
        "sent": base.filter(from_user=me, status=Status.PENDING),
        "accepted": base.filter(Q(from_user=me) | Q(to_user=me), status=Status.ACCEPTED)
                        .order_by("-responded_at", "-created_at"),
    }


def build_tabs(me, active, q=""):
    lists = request_lists(me)
    counts = {key: lists[key].count() for key in ("received", "sent", "accepted")}
    counts["all"] = sum(counts.values())

    tabs = []
    for key, label in TABS:
        params = {}
        if key != "all":
            params["tab"] = key
        if q:
            params["q"] = q
        url = reverse("connections") + (f"?{urlencode(params)}" if params else "")
        tabs.append({"key": key, "label": label, "count": counts[key], "url": url, "active": key == active})

    return tabs, unread_message_count(me)


# ---------- Connections page ----------

@login_required
def connections(request):
    me = request.user
    tab = request.GET.get("tab", "all")
    if tab not in dict(TABS):
        tab = "all"
    q = request.GET.get("q", "").strip()

    tabs, unread = build_tabs(me, tab, q)
    lists = request_lists(me)
    received, sent, accepted = lists["received"], lists["sent"], lists["accepted"]

    if q:
        received = received.filter(search_filter("from_user__", q))
        sent = sent.filter(search_filter("to_user__", q))
        accepted = accepted.filter(
            (Q(from_user=me) & search_filter("to_user__", q))
            | (Q(to_user=me) & search_filter("from_user__", q))
        )

    # "People you may know": anyone you have no request with yet
    suggestions = []
    if tab == "all":
        linked = {me.id}
        for a, b in ConnectionRequest.objects.filter(Q(from_user=me) | Q(to_user=me)).values_list("from_user_id", "to_user_id"):
            linked.update((a, b))
        linked |= Block.hidden_ids(me)
        people = User.objects.filter(is_active=True).exclude(id__in=linked).select_related("profile")
        if q:
            people = people.filter(search_filter("", q))
        suggestions = [person(u) for u in people.order_by("-date_joined")[:6]]

    context = {
        "tab": tab,
        "q": q,
        "tabs": tabs,
        "unread_count": unread,
        "show_received": tab in ("all", "received"),
        "show_sent": tab in ("all", "sent"),
        "show_accepted": tab in ("all", "accepted"),
        "received": [
            {"id": r.id, "person": person(r.from_user), "when": day_label(r.created_at)}
            for r in received
        ],
        "sent": [
            {"id": r.id, "person": person(r.to_user), "when": sent_label(r.created_at)}
            for r in sent
        ],
        "accepted": [
            {"id": r.id, "person": person(r.other_user(me)), "when": f"Connected {short_date(r.responded_at or r.created_at)}"}
            for r in accepted
        ],
        "suggestions": suggestions,
    }
    return render(request, "connections/connections.html", context)


def sent_label(dt):
    label = day_label(dt)
    if label in ("Today", "Yesterday") or label.endswith("ago"):
        label = label.lower()
    return f"Sent {label}"


@login_required
def activity(request):
    """What your connections have been up to."""
    tabs, unread_total = build_tabs(request.user, active=None)
    return render(request, "connections/activity.html", {
        "tabs": tabs,
        "unread_count": unread_total,
        "items": feed_items(request.user, 40),
    })


@login_required
def live_status(request):
    """Small JSON summary the pages poll so counts update without a reload."""
    counts = live_counts(request.user)
    if request.GET.get("event_chats") == "1":
        unread = unread_event_messages(request.user).values("event_id").annotate(total=Count("pk"))
        counts["event_chats"] = {row["event_id"]: row["total"] for row in unread}
    return JsonResponse(counts)


@login_required
def thread_poll(request, user_id):
    """Messages from one connection newer than ?after=<id>, marked read as they are returned."""
    me = request.user
    other = get_object_or_404(User, pk=user_id)
    if not ConnectionRequest.are_connected(me, other):
        raise Http404
    try:
        after = int(request.GET.get("after", 0))
    except ValueError:
        after = 0

    new = list(Message.between(me, other).filter(id__gt=after).order_by("id"))
    Message.objects.filter(
        sender=other, recipient=me, read_at__isnull=True, id__in=[m.id for m in new]
    ).update(read_at=timezone.now())
    mark_messages_seen(me, other)
    return JsonResponse({"messages": [
        {"id": m.id, "body": m.body, "mine": m.sender_id == me.id, "time": clock(m.created_at)}
        for m in new
    ]})


@login_required
@require_POST
def send_request(request, user_id):
    me = request.user
    other = get_object_or_404(User, pk=user_id, is_active=True)
    if other == me or Block.exists_between(me, other):
        raise Http404

    existing = ConnectionRequest.between(me, other).first()
    if existing is None:
        ConnectionRequest.objects.create(from_user=me, to_user=other)
    elif existing.status == Status.PENDING and existing.to_user == me:
        # They already asked you, so connecting just accepts their request
        existing.status = Status.ACCEPTED
        existing.responded_at = timezone.now()
        existing.save()
    elif existing.status == Status.DECLINED and existing.to_user == me:
        # You declined them earlier and changed your mind: send your own request
        existing.from_user, existing.to_user = me, other
        existing.status = Status.PENDING
        existing.created_at = timezone.now()
        existing.responded_at = None
        existing.save()

    return redirect(safe_next(request, reverse("connections")))


@login_required
@require_POST
def respond(request, pk, action):
    me = request.user
    now = timezone.now()

    if action in ("accept", "decline"):
        # Only the person who received the request can answer it
        req = get_object_or_404(ConnectionRequest, pk=pk, to_user=me, status=Status.PENDING)
        req.status = Status.ACCEPTED if action == "accept" else Status.DECLINED
        req.responded_at = now
        req.save()
    elif action == "remove":
        connection = get_object_or_404(request_lists(me)["accepted"], pk=pk)
        connection.delete()
    elif action == "cancel":
        # Only the person who sent the request can cancel it
        req = get_object_or_404(ConnectionRequest, pk=pk, from_user=me, status=Status.PENDING)
        req.delete()
    else:
        raise Http404

    return redirect(safe_next(request, reverse("connections")))


# ---------- Messages page ----------

def event_conversations(user):
    going = Rsvp.objects.filter(user=user, status=Rsvp.GOING).values("event_id")
    return Event.objects.filter(Q(creator=user) | Q(pk__in=going))


def event_bubble(message, user):
    author = message.author.get_full_name() or message.author.username
    return {
        "id": message.pk, "body": message.body, "mine": message.author_id == user.pk,
        "time": f"{author} · {clock(message.created_at)}",
    }


def mark_event_messages_read(messages, user):
    # Record only messages delivered on this page or poll, including older pages.
    receipts = EventMessage.read_by.through
    receipts.objects.bulk_create([
        receipts(eventmessage_id=m.pk, user_id=user.pk)
        for m in messages if m.author_id != user.pk
    ], ignore_conflicts=True)


@login_required
def event_thread_poll(request, event_id):
    event = get_object_or_404(event_conversations(request.user), pk=event_id)
    try:
        after = int(request.GET.get("after", 0))
    except ValueError:
        after = 0
    recent = event.chat_messages.filter(pk__gt=after).select_related("author").order_by("pk")[:100]
    mark_event_messages_read(recent, request.user)
    return JsonResponse({"messages": [event_bubble(m, request.user) for m in recent]})


@login_required
def inbox(request, user_id=None, event_id=None):
    me = request.user

    eligible = event_conversations(me)
    event = get_object_or_404(eligible, pk=event_id) if event_id is not None else None
    if event and request.method == "POST":
        body = request.POST.get("body", "").strip()
        if body and len(body) <= 2000:
            EventMessage.objects.create(event=event, author=me, body=body)
            return redirect("event_chat", event_id=event.pk)

    active_user = None
    if user_id is not None:
        active_user = get_object_or_404(User.objects.select_related("profile"), pk=user_id)
        # You can only message people you're connected with
        if not ConnectionRequest.are_connected(me, active_user):
            raise Http404

    if active_user and request.method == "POST":
        body = request.POST.get("body", "").strip()[:2000]
        if body:
            Message.objects.create(sender=me, recipient=active_user, body=body)
        return redirect("thread", user_id=active_user.id)

    if active_user:
        Message.objects.filter(sender=active_user, recipient=me, read_at__isnull=True).update(read_at=timezone.now())
        mark_messages_seen(me, active_user)

    # Left column: one conversation per accepted connection
    unread_by_sender = dict(
        Message.objects.filter(recipient=me, read_at__isnull=True)
        .values_list("sender").annotate(n=Count("id"))
    )
    conversations = []
    for req in request_lists(me)["accepted"]:
        other = req.other_user(me)
        last = Message.between(me, other).order_by("-created_at").first()
        when_dt = last.created_at if last else (req.responded_at or req.created_at)
        conversations.append({
            "person": person(other),
            "last": last,
            "last_is_mine": bool(last and last.sender_id == me.id),
            "sort_key": when_dt,
            "when": clock(when_dt) if day_label(when_dt) == "Today" else short_date(when_dt),
            "unread": unread_by_sender.get(other.id, 0),
        })
    conversations.sort(key=lambda c: c["sort_key"], reverse=True)

    # Right column: the open conversation, with a divider whenever the day changes
    thread = []
    if active_user:
        previous_day = None
        for msg in Message.between(me, active_user).order_by("created_at"):
            this_day = timezone.localtime(msg.created_at).date()
            thread.append({
                "id": msg.id,
                "body": msg.body,
                "mine": msg.sender_id == me.id,
                "time": clock(msg.created_at),
                "day": day_label(msg.created_at) if this_day != previous_day else None,
            })
            previous_day = this_day

    history_page = None
    if event:
        pages = Paginator(event.chat_messages.select_related("author").order_by("pk"), 40)
        history_page = pages.get_page(request.GET.get("page", pages.num_pages))
        mark_event_messages_read(history_page, me)
        thread = [event_bubble(m, me) for m in history_page]
    tabs, unread_total = build_tabs(me, active=None)
    latest = EventMessage.objects.filter(event_id=OuterRef("pk")).order_by("-pk")
    unread = unread_event_messages(me).filter(event_id=OuterRef("pk")).values("event_id").annotate(n=Count("pk"))
    event_chats = eligible.annotate(
        unread=Subquery(unread.values("n")[:1]),
        last_body=Subquery(latest.values("body")[:1]),
        last_post=Subquery(latest.values("created_at")[:1]),
    ).order_by("-last_post", "-date", "title")

    return render(request, "connections/messages.html", {
        "event_chats": event_chats,
        "event": event,
        "history_page": history_page,
        "invalid_event_message": bool(event and request.method == "POST"),
        "tabs": tabs,
        "unread_count": unread_total,
        "conversations": conversations,
        "active": person(active_user) if active_user else None,
        "thread": thread,
        "last_id": thread[-1]["id"] if thread else 0,
    })
