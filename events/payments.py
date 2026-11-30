"""Who owes whom for a ride, and the Venmo / Cash App links to settle it.

The links open the other app with the recipient, amount and note filled in.
Connectrs never handles money, so "paid" is a record the people involved set themselves."""
from urllib.parse import quote

from .models import Payment, Rsvp


def venmo_link(handle, amount, note):
    return f"https://venmo.com/{quote(handle)}?txn=pay&amount={amount:.2f}&note={quote(note)}"


def cashapp_link(tag, amount):
    return f"https://cash.app/${quote(tag)}/{amount:.2f}"


def payers_for(event, rsvps, payee):
    """Everyone who owes the payee: going riders, plus the creator when someone else drives."""
    users = []
    if event.creator_id != payee.id:
        users.append(event.creator)
    for r in rsvps:
        if r.status == Rsvp.GOING and r.user_id != payee.id and r.user not in users:
            users.append(r.user)
    return users


def can_mark(me, payee, payer_ids, payer_id):
    """The rider can mark their own share. The person being paid can mark anyone's."""
    return payer_id in payer_ids and (me.id == payer_id or me.id == payee.id)


def payment_context(event, rsvps, me):
    """What the event page needs to show payments, or None if there is nothing to show."""
    if not event.has_payments or not me.is_authenticated:
        return None
    payee = event.payee
    payers = payers_for(event, rsvps, payee)
    payer_ids = {u.id for u in payers}
    if me.id != payee.id and me.id not in payer_ids:
        return None  # only people on the ride see payment details

    paid = {p.payer_id: p for p in Payment.objects.filter(event=event)}
    amount = event.price_per_person
    note = f"Connectrs ride: {event.title}"[:100]
    profile = getattr(payee, "profile", None)
    venmo = getattr(profile, "venmo_username", "")
    cashapp = getattr(profile, "cashapp_tag", "")
    is_payee = me.id == payee.id

    return {
        "payee": payee,
        "amount": amount,
        "is_payee": is_payee,
        "i_paid": me.id in paid,
        "venmo_url": venmo_link(venmo, amount, note) if venmo else "",
        "cashapp_url": cashapp_link(cashapp, amount) if cashapp else "",
        "payers": [{"user": u, "paid": u.id in paid} for u in payers],
        "paid_count": sum(1 for u in payers if u.id in paid),
    }
