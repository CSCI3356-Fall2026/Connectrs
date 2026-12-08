// Keeps pages in sync with what other users do, by polling small JSON endpoints.
(function () {
    var body = document.body;
    var INTERVAL = 8000;

    function getJSON(url) {
        return fetch(url, { credentials: "same-origin", headers: { "Accept": "application/json" } })
            .then(function (r) { return r.ok ? r.json() : null; })
            .catch(function () { return null; });
    }

    function typing() {
        var el = document.activeElement;
        return el && /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName);
    }

    // Navbar badge: new requests and unread messages
    var liveUrl = body.dataset.liveUrl;
    var eventRows = document.querySelectorAll("[data-event-chat]");
    function updateBadge(data) {
        var badge = document.getElementById("nav-alerts");
        if (!badge || !data) return;
        var total = data.pending_requests + data.unread_messages;
        badge.textContent = total;
        badge.hidden = total === 0;
        var messagesTab = document.querySelector("[data-message-count]");
        if (messagesTab) {
            messagesTab.textContent = data.unread_messages;
            messagesTab.hidden = !data.unread_messages;
            messagesTab.setAttribute("aria-label", data.unread_messages + " unread");
        }
        if (data.event_chats) {
            eventRows.forEach(function (row) {
                var count = data.event_chats[row.dataset.eventChat] || 0;
                var pill = row.querySelector(".dm-unread");
                pill.textContent = count;
                pill.setAttribute("aria-label", count + " unread");
                pill.hidden = count === 0;
                row.classList.toggle("is-unread", count > 0);
            });
        }
    }

    // Events, Home and event detail pages reload when events or RSVPs change
    var eventsUrl = body.dataset.eventsUrl;
    var watchEvents = document.querySelector("[data-live-events]");
    var eventsVersion = null;

    // Open conversation: append new messages
    var list = document.getElementById("dm-messages");
    function appendMessages(data) {
        if (!data || !data.messages.length) return;
        var start = list.querySelector(".dm-start");
        if (start) start.remove();
        data.messages.forEach(function (m) {
            var wrap = document.createElement("div");
            wrap.className = "dm-msg" + (m.mine ? " is-mine" : "");
            wrap.dataset.id = m.id;
            var bubble = document.createElement("p");
            bubble.className = "dm-bubble";
            m.body.split("\n").forEach(function (line, i) {
                if (i) bubble.appendChild(document.createElement("br"));
                bubble.appendChild(document.createTextNode(line));
            });
            var stamp = document.createElement("span");
            stamp.className = "dm-stamp";
            stamp.textContent = m.time;
            wrap.appendChild(bubble);
            wrap.appendChild(stamp);
            list.appendChild(wrap);
            list.dataset.last = m.id;
        });
        list.scrollTop = list.scrollHeight;
    }

    function tick() {
        if (document.hidden) return;
        if (liveUrl) getJSON(liveUrl + (eventRows.length ? "?event_chats=1" : "")).then(updateBadge);
        if (list && list.dataset.pollUrl) {
            getJSON(list.dataset.pollUrl + "?after=" + (list.dataset.last || 0)).then(appendMessages);
        }
        if (watchEvents && eventsUrl) {
            getJSON(eventsUrl).then(function (data) {
                if (!data) return;
                if (eventsVersion === null) { eventsVersion = data.version; return; }
                if (data.version !== eventsVersion && !typing()) window.location.reload();
            });
        }
    }

    if (watchEvents && eventsUrl) getJSON(eventsUrl).then(function (d) { if (d) eventsVersion = d.version; });
    setInterval(tick, INTERVAL);
    document.addEventListener("visibilitychange", function () { if (!document.hidden) tick(); });
})();
