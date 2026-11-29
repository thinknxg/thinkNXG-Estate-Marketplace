/* thinkNXG Estate Marketplace — public website behaviour (no build step, no dependencies besides
   Leaflet on map pages). All server calls go to whitelisted methods; nothing here is trusted by
   the server. */
(function () {
  "use strict";
  const MP = window.MP || { T: {} };
  const T = MP.T || {};
  const $ = (s, el) => (el || document).querySelector(s);
  const $$ = (s, el) => Array.from((el || document).querySelectorAll(s));
  const API = "/api/method/thinknxg_estate_marketplace.api.";

  function csrf() { return (window.frappe && window.frappe.csrf_token) || ""; }

  async function call(method, args, opts) {
    opts = opts || {};
    const get = opts.method === "GET";
    let url = API + method;
    const init = { method: get ? "GET" : "POST", headers: { Accept: "application/json" }, credentials: "same-origin" };
    if (get) {
      url += "?" + new URLSearchParams(args || {}).toString();
    } else if (args instanceof FormData) {
      init.body = args; init.headers["X-Frappe-CSRF-Token"] = csrf();
    } else {
      init.body = new URLSearchParams(Object.entries(args || {}).map(([k, v]) =>
        [k, typeof v === "object" && v !== null ? JSON.stringify(v) : (v == null ? "" : String(v))]));
      init.headers["X-Frappe-CSRF-Token"] = csrf();
    }
    const r = await fetch(url, init);
    let data = {};
    try { data = await r.json(); } catch (e) { /* empty body */ }
    if (!r.ok) {
      let msg = T.error;
      try {
        const sm = data._server_messages && JSON.parse(data._server_messages);
        if (sm && sm.length) msg = JSON.parse(sm[0]).message || msg;
        else if (data.exception) msg = String(data.exception).split(":").slice(1).join(":").trim() || msg;
      } catch (e) { /* keep default */ }
      const err = new Error(stripTags(msg)); err.status = r.status; throw err;
    }
    return data.message;
  }
  window.mpCall = call;

  function stripTags(s) { const d = document.createElement("div"); d.innerHTML = s || ""; return d.textContent || ""; }
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }
  window.mpEsc = esc;

  function toast(msg) {
    const t = $("#mp-toast"); if (!t) return;
    t.textContent = msg; t.classList.add("is-on");
    clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove("is-on"), 3200);
  }
  window.mpToast = toast;

  function needLogin() {
    toast(T.signin);
    setTimeout(() => { location.href = "/login?redirect-to=" + encodeURIComponent(location.pathname + location.search); }, 900);
  }

  // ------------------------------------------------------------------ header
  const burger = $("[data-mp-burger]");
  if (burger) burger.addEventListener("click", () => {
    const nav = $("#mp-nav"); nav.classList.toggle("is-open");
    burger.setAttribute("aria-expanded", nav.classList.contains("is-open"));
  });
  const lang = $("[data-mp-lang]");
  if (lang) lang.addEventListener("change", async () => {
    try { await call("public.set_language", { lang: lang.value }); } catch (e) { /* cookie fallback */ }
    document.cookie = "preferred_language=" + lang.value + ";path=/;max-age=31536000;samesite=lax";
    location.reload();
  });

  // ------------------------------------------------------------------ autocomplete
  $$("[data-mp-ac]").forEach((input) => {
    const box = input.closest(".mp-ac");
    const list = $(".mp-ac-list", box);
    const hidden = $("[data-mp-ac-value]", box);
    let timer, items = [], active = -1;
    input.addEventListener("input", () => {
      if (hidden) hidden.value = "";
      clearTimeout(timer);
      const term = input.value.trim();
      if (term.length < 2) { list.classList.remove("is-open"); return; }
      timer = setTimeout(async () => {
        try { items = await call("public.autocomplete", { term }, { method: "GET" }) || []; } catch (e) { items = []; }
        active = -1;
        list.innerHTML = items.map((it, i) => `<div class="mp-ac-item" role="option" data-i="${i}"><span>${esc(it.label)}</span><small>${esc(it.kind || it.type)}</small></div>`).join("") ||
          `<div class="mp-ac-item"><small>${esc(T.noResults)}</small></div>`;
        list.classList.add("is-open");
      }, 180);
    });
    function choose(it) {
      if (!it) return;
      list.classList.remove("is-open");
      if (it.type === "project") { location.href = "/project/" + it.value; return; }
      if (it.type === "account") { location.href = "/" + (it.kind === "Developer" ? "developer" : "agency") + "/" + it.value; return; }
      input.value = it.label;
      if (hidden) hidden.value = it.value;
    }
    list.addEventListener("mousedown", (e) => { const el = e.target.closest("[data-i]"); if (el) { e.preventDefault(); choose(items[+el.dataset.i]); } });
    input.addEventListener("keydown", (e) => {
      const els = $$(".mp-ac-item[data-i]", list);
      if (e.key === "ArrowDown") { active = Math.min(active + 1, els.length - 1); }
      else if (e.key === "ArrowUp") { active = Math.max(active - 1, 0); }
      else if (e.key === "Enter" && active >= 0) { e.preventDefault(); choose(items[active]); return; }
      else return;
      els.forEach((el, i) => el.classList.toggle("is-active", i === active));
    });
    input.addEventListener("blur", () => setTimeout(() => list.classList.remove("is-open"), 150));
  });

  // ------------------------------------------------------------------ hero search
  const hero = $("[data-mp-hero]");
  if (hero) {
    let purpose = "buy";
    const cat = $("[name=category]", hero);
    const filterCats = () => {
      $$("option", cat).forEach((o) => {
        if (!o.value) return;
        const seg = o.dataset.segment;
        const ok = purpose === "commercial" ? ["Commercial", "Hospitality", "Land"].includes(seg)
          : purpose === "rent" ? seg === "Residential" : purpose === "buy" ? ["Residential", "Land"].includes(seg) : true;
        o.hidden = !ok; if (!ok && o.selected) cat.value = "";
      });
    };
    $$(".mp-tab", hero).forEach((tab) => tab.addEventListener("click", () => {
      $$(".mp-tab", hero).forEach((t) => { t.classList.remove("is-active"); t.setAttribute("aria-selected", "false"); });
      tab.classList.add("is-active"); tab.setAttribute("aria-selected", "true");
      purpose = tab.dataset.purpose; filterCats();
    }));
    filterCats();
    hero.addEventListener("submit", (e) => {
      e.preventDefault();
      const fd = new FormData(hero);
      const loc = fd.get("location");
      if (purpose === "new-projects") { location.href = "/new-projects" + (loc ? "?location=" + encodeURIComponent(loc) : ""); return; }
      const q = new URLSearchParams();
      ["category", "bedrooms", "max_price"].forEach((k) => fd.get(k) && q.set(k, fd.get(k)));
      if (!loc && fd.get("q")) q.set("q", fd.get("q"));
      location.href = "/" + purpose + (loc ? "/" + loc : "") + (q.toString() ? "?" + q : "");
    });
  }

  // ------------------------------------------------------------------ search page
  const S = window.MP_SEARCH;
  if (S) {
    const top = $("[data-mp-search-form]");
    const filters = $("[data-mp-filter-form]");
    const current = new URLSearchParams(location.search);
    function go(changes) {
      const params = new URLSearchParams(location.search);
      params.delete("page");
      Object.entries(changes || {}).forEach(([k, v]) => { if (v === "" || v == null) params.delete(k); else params.set(k, v); });
      let base = S.base;
      if (changes && "__purpose" in changes) {
        const p = changes.__purpose; params.delete("__purpose");
        base = (p === "all" ? "/search" : "/" + p) + (S.params.location ? "/" + S.params.location : "");
      }
      if (changes && "__location" in changes) {
        const l = changes.__location; params.delete("__location");
        const p = (S.params.purpose && S.params.purpose !== "all") ? "/" + S.params.purpose : "/search";
        base = p + (l ? "/" + l : "");
      }
      location.href = base + (params.toString() ? "?" + params : "");
    }
    if (top) top.addEventListener("submit", (e) => {
      e.preventDefault();
      const fd = new FormData(top);
      const loc = fd.get("location");
      const changes = { category: fd.get("category"), q: loc ? "" : fd.get("q") };
      if (loc !== (S.params.location || "")) changes.__location = loc;
      go(changes);
    });
    const purposeSel = $("[data-mp-purpose]");
    if (purposeSel) purposeSel.addEventListener("change", () => go({ __purpose: purposeSel.value, transaction_type: "" }));
    $$("[data-mp-seg]").forEach((seg) => seg.addEventListener("click", (e) => {
      const b = e.target.closest("button"); if (!b) return;
      $$("button", seg).forEach((x) => x.classList.toggle("is-on", x === b));
      if (window.innerWidth > 980) go({ [seg.dataset.mpSeg]: b.dataset.v });
    }));
    if (filters) {
      filters.addEventListener("change", (e) => { if (window.innerWidth > 980 && e.target.type !== "date" || e.target.type === "checkbox" && window.innerWidth > 980) submitFilters(); });
      filters.addEventListener("submit", (e) => { e.preventDefault(); submitFilters(); });
    }
    function submitFilters() {
      const fd = new FormData(filters);
      const changes = {};
      ["rental_term", "min_price", "max_price", "currency", "min_area", "max_area", "furnishing", "completion_status", "available_by"].forEach((k) => { changes[k] = fd.get(k) || ""; });
      ["verified", "featured", "parking", "balcony", "swimming_pool", "garden", "pet_friendly"].forEach((k) => { changes[k] = fd.get(k) ? "1" : ""; });
      changes.amenities = fd.getAll("amenities").join(",");
      $$("[data-mp-seg]").forEach((seg) => { const on = $("button.is-on", seg); changes[seg.dataset.mpSeg] = on ? on.dataset.v : ""; });
      go(changes);
    }
    const sort = $("[data-mp-sort]");
    if (sort) sort.addEventListener("change", () => go({ sort: sort.value === "relevance" ? "" : sort.value }));
    $$("[data-mp-view]").forEach((b) => b.addEventListener("click", () => go({ view: b.dataset.mpView === "grid" ? "" : b.dataset.mpView })));
    const fOpen = $("[data-mp-filters-open]"), fClose = $("[data-mp-filters-close]");
    if (fOpen) fOpen.addEventListener("click", () => $("#mp-filters").classList.add("is-open"));
    if (fClose) fClose.addEventListener("click", () => $("#mp-filters").classList.remove("is-open"));

    // save search
    const modal = $("#mp-save-modal");
    $$("[data-mp-save-search]").forEach((b) => b.addEventListener("click", () => {
      if (!MP.user) return needLogin();
      modal.classList.add("is-open");
    }));
    const saveForm = $("[data-mp-save-form]");
    if (saveForm) saveForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(saveForm);
      const params = Object.assign({}, S.params);
      try {
        await call("visitor.save_search", { params, name: fd.get("name"), frequency: fd.get("frequency"),
          channel: fd.get("channel"), whatsapp_number: fd.get("whatsapp_number") });
        modal.classList.remove("is-open"); toast(T.searchSaved);
      } catch (err) { toast(err.message); }
    });
    if (current.get("view") === "map") initSearchMap();
  }

  function priceShort(p) {
    if (p.price_on_request) return "—";
    const v = Number(p.price || 0);
    const n = v >= 1e6 ? (v / 1e6).toFixed(v >= 1e7 ? 0 : 1) + "M" : v >= 1e3 ? Math.round(v / 1e3) + "K" : String(v);
    return (p.currency || "") + " " + n;
  }

  function initSearchMap() {
    const el = $("#mp-map"); if (!el || !window.L) return;
    const m = MP.map || {};
    const map = L.map(el, { scrollWheelZoom: true }).setView([m.lat || 23.6, m.lng || 58.4], m.zoom || 11);
    L.tileLayer(m.tiles, { attribution: m.attribution, maxZoom: 19 }).addTo(map);
    const layer = L.layerGroup().addTo(map);
    let first = true;
    async function load(bounds) {
      const params = Object.assign({}, S.params);
      if (bounds) Object.assign(params, { north: bounds.getNorth(), south: bounds.getSouth(), east: bounds.getEast(), west: bounds.getWest() });
      let pts = [];
      try { pts = await call("public.map_points", params, { method: "GET" }) || []; } catch (e) { return; }
      layer.clearLayers();
      const ll = [];
      pts.forEach((p) => {
        const icon = L.divIcon({ className: "", html: `<span class="mp-pin${p.featured_level ? " is-featured" : ""}">${esc(priceShort(p))}</span>`, iconSize: null });
        const mk = L.marker([p.latitude, p.longitude], { icon }).addTo(layer);
        mk.bindPopup(`<a class="mp-mapcard" href="/listing/${esc(p.route)}">${p.cover_image ? `<img src="${esc(p.cover_image)}" alt="">` : ""}<b>${esc(p.title)}</b><br>${esc(priceShort(p))}</a>`);
        ll.push([p.latitude, p.longitude]);
      });
      if (first && ll.length) { map.fitBounds(ll, { padding: [30, 30], maxZoom: 15 }); }
      first = false;
    }
    load();
    let t; map.on("moveend", () => { if (first) return; clearTimeout(t); t = setTimeout(() => load(map.getBounds()), 350); });
  }

  // ------------------------------------------------------------------ wishlist and compare
  document.addEventListener("click", async (e) => {
    const save = e.target.closest("[data-mp-save]");
    if (save) {
      e.preventDefault();
      if (!MP.user) return needLogin();
      try {
        const r = await call("visitor.toggle_wishlist", { listing: save.dataset.mpSave });
        $$(`[data-mp-save="${save.dataset.mpSave}"]`).forEach((b) => b.classList.toggle("is-on", r.saved));
        toast(r.saved ? T.saved : T.removed);
      } catch (err) { toast(err.message); }
      return;
    }
    const cmp = e.target.closest("[data-mp-compare]");
    if (cmp) { e.preventDefault(); toggleCompare(cmp.dataset.mpCompare, cmp.dataset.img); return; }
    if (e.target.closest("[data-mp-tray-clear]")) { saveCompare([]); return; }
    const close = e.target.closest("[data-mp-close]");
    if (close) { close.closest(".mp-modal").classList.remove("is-open"); return; }
    if (e.target.classList && e.target.classList.contains("mp-modal")) { e.target.classList.remove("is-open"); return; }
    const share = e.target.closest("[data-mp-share]");
    if (share) {
      const url = share.dataset.mpShare;
      const listing = $("[data-mp-listing]");
      if (listing) track(listing.dataset.mpListing, "shares");
      if (navigator.share) { try { await navigator.share({ title: share.dataset.title, url }); } catch (err) { /* dismissed */ } }
      else { try { await navigator.clipboard.writeText(url); toast(T.copied); } catch (err) { prompt("", url); } }
      return;
    }
    const reveal = e.target.closest("[data-mp-reveal]");
    if (reveal) {
      e.preventDefault();
      try {
        const r = await call("public.reveal_contact", { listing: reveal.dataset.listing, agent: reveal.dataset.agent || "", channel: reveal.dataset.mpReveal });
        if (reveal.dataset.mpReveal === "whatsapp" && r.whatsapp_link) {
          const msg = encodeURIComponent((document.title || "") + " " + location.href);
          window.open(r.whatsapp_link + "?text=" + msg, "_blank", "noopener");
        } else if (r.phone) {
          reveal.innerHTML = `<a href="tel:${esc(r.phone)}" style="color:inherit">${esc(r.phone)}</a>`;
          location.href = "tel:" + r.phone;
        }
      } catch (err) { toast(err.message); }
      return;
    }
    const rep = e.target.closest("[data-mp-report]");
    if (rep) { $("#mp-report-modal").classList.add("is-open"); return; }
  });

  function loadCompare() { try { return JSON.parse(localStorage.getItem("mp_compare") || "[]"); } catch (e) { return []; } }
  function saveCompare(items) { try { localStorage.setItem("mp_compare", JSON.stringify(items)); } catch (e) { /* private mode */ } renderTray(); }
  function toggleCompare(name, img) {
    let items = loadCompare();
    if (items.some((i) => i.name === name)) items = items.filter((i) => i.name !== name);
    else { if (items.length >= 4) return toast(T.compareMax); items.push({ name, img }); }
    saveCompare(items);
  }
  function renderTray() {
    const tray = $("#mp-tray"); if (!tray) return;
    const items = loadCompare();
    tray.classList.toggle("is-open", items.length > 0 && !location.pathname.startsWith("/compare"));
    $("#mp-tray-items").innerHTML = items.map((i) => i.img ? `<img src="${esc(i.img)}" alt="">` : `<span class="mp-badge">${esc(i.name)}</span>`).join("");
    $("#mp-tray-go").href = "/compare?l=" + items.map((i) => i.name).join(",");
    $$("[data-mp-compare]").forEach((b) => b.classList.toggle("is-on", items.some((i) => i.name === b.dataset.mpCompare)));
  }
  renderTray();

  // ------------------------------------------------------------------ enquiry forms
  $$("[data-mp-enquiry]").forEach((form) => {
    $("[name=form_ts]", form).value = String(Date.now() / 1000);
    const params = new URLSearchParams(location.search);
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const out = $("[data-mp-result]", form);
      const btn = $("button[type=submit]", form);
      if (!form.reportValidity()) return;
      const data = Object.fromEntries(new FormData(form).entries());
      ["utm_source", "utm_medium", "utm_campaign"].forEach((k) => params.get(k) && (data[k] = params.get(k)));
      data.page_url = location.href;
      btn.disabled = true;
      try {
        await call("public.enquire", data);
        out.className = "mp-alert ok"; out.textContent = T.sent; out.hidden = false;
        form.reset(); $("[name=form_ts]", form).value = String(Date.now() / 1000);
      } catch (err) { out.className = "mp-alert danger"; out.textContent = err.message; out.hidden = false; }
      btn.disabled = false;
    });
  });
  $$("[data-mp-leadtab]").forEach((tab) => tab.addEventListener("click", () => {
    const box = tab.closest(".mp-contact");
    $$("[data-mp-leadtab]", box).forEach((t) => t.classList.toggle("is-active", t === tab));
    const form = $("[data-mp-enquiry]", box);
    $("[name=lead_type]", form).value = tab.dataset.mpLeadtab;
    const v = $("[data-mp-viewing]", form); if (v) v.hidden = tab.dataset.mpLeadtab !== "Viewing Request";
  }));

  // report
  const reportForm = $("[data-mp-report-form]");
  if (reportForm) {
    $("[name=form_ts]", reportForm).value = String(Date.now() / 1000);
    reportForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      try { await call("public.report", Object.fromEntries(new FormData(reportForm).entries()));
        $("#mp-report-modal").classList.remove("is-open"); toast(T.reported); }
      catch (err) { toast(err.message); }
    });
  }

  // ------------------------------------------------------------------ listing page
  function track(listing, event) {
    call("public.track", { listing, event }).catch(() => { /* analytics never blocks */ });
  }
  const detail = $("[data-mp-listing]");
  if (detail) {
    const name = detail.dataset.mpListing;
    track(name, "views");
    try {
      const recent = JSON.parse(localStorage.getItem("mp_recent") || "[]").filter((n) => n !== name);
      recent.unshift(name); localStorage.setItem("mp_recent", JSON.stringify(recent.slice(0, 12)));
    } catch (e) { /* private mode */ }
    if (MP.user) call("visitor.record_view", { listing: name }).catch(() => {});
    $$("[data-mp-reveal]").forEach((b) => b.addEventListener("click", () => track(name, "contact_clicks"), { once: true }));

    const dm = $("#mp-detail-map");
    if (dm && window.L) {
      const g = JSON.parse(dm.dataset.geo); const m = MP.map || {};
      const map = L.map(dm, { scrollWheelZoom: false }).setView([g.lat, g.lng], g.precise ? 15 : 13);
      L.tileLayer(m.tiles, { attribution: m.attribution, maxZoom: 19 }).addTo(map);
      if (g.precise) L.marker([g.lat, g.lng]).addTo(map);
      else L.circle([g.lat, g.lng], { radius: 700, color: "#0f9d8f", fillOpacity: 0.15 }).addTo(map);
    }
    document.body.classList.add("has-mobilebar");
  }

  // ------------------------------------------------------------------ gallery lightbox
  const gal = $("[data-mp-gallery]");
  const lb = $("#mp-lightbox");
  if (gal && lb) {
    const data = JSON.parse(gal.dataset.mpGallery || "{}");
    let idx = 0;
    const show = (i) => { idx = (i + data.images.length) % data.images.length; $("img", lb).src = data.images[idx]; $("img", lb).alt = data.captions[idx] || "";
      $(".count", lb).textContent = (idx + 1) + " / " + data.images.length; };
    gal.addEventListener("click", (e) => { const a = e.target.closest("a[data-index]"); if (!a || !data.images.length) return; e.preventDefault(); show(+a.dataset.index); lb.classList.add("is-open"); });
    $(".close", lb).addEventListener("click", () => lb.classList.remove("is-open"));
    $(".prev", lb).addEventListener("click", () => show(idx + (MP.rtl ? 1 : -1)));
    $(".next", lb).addEventListener("click", () => show(idx + (MP.rtl ? -1 : 1)));
    document.addEventListener("keydown", (e) => {
      if (!lb.classList.contains("is-open")) return;
      if (e.key === "Escape") lb.classList.remove("is-open");
      if (e.key === "ArrowLeft") show(idx - 1);
      if (e.key === "ArrowRight") show(idx + 1);
    });
  }

  // ------------------------------------------------------------------ recently viewed (home)
  const recentBox = $("[data-mp-recent]");
  if (recentBox) {
    let names = [];
    try { names = JSON.parse(localStorage.getItem("mp_recent") || "[]"); } catch (e) { /* none */ }
    if (names.length) call("public.cards", { names: names.slice(0, 8).join(",") }, { method: "GET" }).then((rows) => {
      if (!rows || !rows.length) return;
      recentBox.innerHTML = rows.map(miniCard).join("");
      $("#recently-viewed-section").hidden = false;
    }).catch(() => {});
  }
  function miniCard(r) {
    return `<article class="mp-card"><div class="mp-card-media"><img src="${esc(r.cover_image || "/assets/thinknxg_estate_marketplace/images/placeholder.svg")}" alt="" loading="lazy"></div>
      <div class="mp-card-body"><div class="mp-price">${esc(priceShort(r))}</div><a class="mp-card-title mp-card-link" href="/listing/${esc(r.route)}">${esc(r.title)}</a>
      <div class="mp-card-loc">${esc(r.location_label)}</div></div></article>`;
  }
  window.mpMiniCard = miniCard;
})();
