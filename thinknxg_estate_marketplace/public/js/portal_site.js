/* Participant website behaviour: menu, gallery, enquiry forms and contact-click tracking. */
(function () {
  "use strict";
  var PP = window.PP || {};
  function post(method, data) {
    return fetch(PP.api + method, {
      method: "POST", headers: {"Content-Type": "application/json", "Accept": "application/json"},
      body: JSON.stringify(data), credentials: "same-origin"
    }).then(function (r) { return r.json().then(function (j) { return {ok: r.ok, body: j}; }); });
  }
  function utm() {
    var q = new URLSearchParams(location.search), out = {};
    ["utm_source", "utm_medium", "utm_campaign"].forEach(function (k) { if (q.get(k)) out[k] = q.get(k); });
    try {
      if (Object.keys(out).length) sessionStorage.setItem("pp_utm", JSON.stringify(out));
      else out = JSON.parse(sessionStorage.getItem("pp_utm") || "{}");
    } catch (e) {}
    return out;
  }
  var burger = document.querySelector("[data-pp-burger]");
  if (burger) burger.addEventListener("click", function () {
    var open = document.getElementById("pp-nav").classList.toggle("is-open");
    burger.setAttribute("aria-expanded", open ? "true" : "false");
  });
  document.querySelectorAll("[data-pp-thumb]").forEach(function (b) {
    b.addEventListener("click", function () {
      var img = document.getElementById("pp-main-img"); if (img) img.src = b.getAttribute("data-pp-thumb");
    });
  });
  document.addEventListener("click", function (e) {
    var el = e.target.closest("[data-pp-click]"); if (!el) return;
    var body = JSON.stringify({site: PP.site, kind: el.getAttribute("data-pp-click"), listing: el.getAttribute("data-listing") || ""});
    if (navigator.sendBeacon) navigator.sendBeacon(PP.api + "track_contact", new Blob([body], {type: "application/json"}));
    else post("track_contact", JSON.parse(body));
  });
  document.querySelectorAll("[data-pp-enquiry]").forEach(function (form) {
    var msg = form.querySelector(".pp-form-msg");
    function say(text, bad) { msg.hidden = false; msg.textContent = text; msg.classList.toggle("is-error", !!bad); }
    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var f = form.elements;
      if (!f.full_name.value.trim()) return say("Please enter your name.", true);
      if (!f.email.value.trim() && !f.phone.value.trim()) return say("Please give an email address or a phone number.", true);
      if (!f.consent.checked) return say("Please agree to be contacted so we can reply.", true);
      var btn = form.querySelector("button[type=submit]"); btn.disabled = true;
      var data = {
        site: PP.site, kind: form.dataset.kind, listing: form.dataset.listing || "", project: form.dataset.project || "",
        agent: form.dataset.agent || "", full_name: f.full_name.value, email: f.email.value, phone: f.phone.value,
        message: f.message.value, consent: 1, website: f.website.value, page_url: location.href,
        preferred_date: f.preferred_date ? f.preferred_date.value : "", utm: JSON.stringify(utm())
      };
      post("enquire", data).then(function (r) {
        btn.disabled = false;
        if (r.ok) { form.reset(); say("Thank you. Your enquiry has been sent and the team will reply soon."); }
        else say(((r.body && r.body._server_messages) ? JSON.parse(JSON.parse(r.body._server_messages)[0]).message : "") ||
                 "We could not send your enquiry. Please try again.", true);
      }).catch(function () { btn.disabled = false; say("We could not send your enquiry. Please try again.", true); });
    });
  });
})();
