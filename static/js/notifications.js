// Keeps the bell's unread number up to date without reloading the page.
(function () {
    var bell = document.querySelector(".notif-bell");
    if (!bell) return;
    var count = document.getElementById("notif-count");

    function check() {
        if (document.hidden) return;
        fetch(bell.dataset.unreadUrl, { credentials: "same-origin", headers: { "Accept": "application/json" } })
            .then(function (r) { return r.ok ? r.json() : null; })
            .then(function (data) {
                if (!data) return;
                count.textContent = data.unread;
                count.hidden = data.unread === 0;
            })
            .catch(function () {});
    }

    setInterval(check, 8000);
    document.addEventListener("visibilitychange", check);
})();
