/* thinkNXG Estate Marketplace — portal (buyers, tenants, owners, agents, agencies, developers,
   ERP customers). Renders sections from the portal / billing / visitor APIs. Every permission is
   enforced by the server; the client only hides what the user cannot use. */
(function () {
  "use strict";
  const P = window.MP_PORTAL; if (!P) return;
  const call = window.mpCall, esc = window.mpEsc, toast = window.mpToast;
  const T = P.T;
  const root = document.getElementById("mp-portal");
  const side = document.getElementById("mp-side");
  let ctx = null;
  let account = null;
  try { account = localStorage.getItem("mp_account"); } catch (e) { /* private mode */ }

  const $ = (s, el) => (el || document).querySelector(s);
  const $$ = (s, el) => Array.from((el || document).querySelectorAll(s));
  const money = (v, c) => (c ? c + " " : "") + Number(v || 0).toLocaleString(undefined, { maximumFractionDigits: 3 });
  const date = (v) => v ? new Date(String(v).replace(" ", "T")).toLocaleDateString() : "—";
  const dt = (v) => v ? new Date(String(v).replace(" ", "T")).toLocaleString() : "—";
  const STATUS = { Published: "ok", Active: "ok", Paid: "ok", Approved: "ok", Delivered: "ok", Healthy: "ok", Confirmed: "ok", Won: "ok", Verified: "ok", Success: "ok",
    "Pending Review": "warn", Pending: "warn", "Pending Payment": "warn", Trial: "warn", Grace: "warn", Degraded: "warn", Requested: "warn", New: "warn", "Under Review": "warn",
    Rejected: "danger", Suspended: "danger", Failed: "danger", Dead: "danger", Failing: "danger", Expired: "danger", Lost: "danger", Revoked: "danger" };
  const badge = (s) => `<span class="mp-badge ${STATUS[s] || "soft"}">${esc(s || "—")}</span>`;
  const api = (m, a, o) => call(m, Object.assign({}, a || {}, account && !("account" in (a || {})) ? { account } : {}), o);
  const get = (m, a) => api(m, a, { method: "GET" });
  const isAdmin = () => ctx && ctx.member_role === "Admin";
  const ent = () => (ctx && ctx.entitlements) || {};

  function table(cols, rows, empty) {
    if (!rows || !rows.length) return `<div class="mp-empty">${esc(empty || "—")}</div>`;
    return `<div class="mp-tablewrap"><table class="mp-table"><thead><tr>${cols.map((c) => `<th class="${c.num ? "num" : ""}">${esc(c.label)}</th>`).join("")}</tr></thead>
      <tbody>${rows.map((r) => `<tr>${cols.map((c) => `<td class="${c.num ? "num" : ""}">${c.render ? c.render(r) : esc(r[c.key] == null ? "—" : r[c.key])}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
  }
  function head(title, sub, actions) {
    return `<div class="mp-row" style="margin-bottom:6px"><div><h1>${esc(title)}</h1>${sub ? `<p class="mp-muted" style="margin:0">${sub}</p>` : ""}</div><span class="mp-spacer"></span>${actions || ""}</div>`;
  }
  function kpi(label, value, small) { return `<div class="mp-kpi"><span>${esc(label)}</span><b>${esc(value)}</b>${small ? `<small>${esc(small)}</small>` : ""}</div>`; }
  function field(name, label, input, wide) { return `<label class="mp-field${wide ? " wide" : ""}"><label>${esc(label)}</label>${input}</label>`; }
  function input(name, value, attrs) { return `<input class="mp-input" name="${name}" value="${esc(value == null ? "" : value)}" ${attrs || ""}>`; }
  function select(name, options, value, attrs) {
    return `<select class="mp-select" name="${name}" ${attrs || ""}>${options.map((o) => { const [v, l] = Array.isArray(o) ? o : [o, o];
      return `<option value="${esc(v)}" ${String(v) === String(value == null ? "" : value) ? "selected" : ""}>${esc(l)}</option>`; }).join("")}</select>`;
  }
  function modal(html) {
    const m = document.createElement("div");
    m.className = "mp-modal is-open";
    m.innerHTML = `<div class="mp-modal-card">${html}</div>`;
    m.addEventListener("click", (e) => { if (e.target === m || e.target.closest("[data-close]")) m.remove(); });
    document.body.appendChild(m);
    return m;
  }
  async function act(fn, ok) { try { const r = await fn(); if (ok) toast(ok); return r; } catch (e) { toast(e.message); throw e; } }
  function formData(form) {
    const out = {};
    new FormData(form).forEach((v, k) => { if (k in out) { out[k] = [].concat(out[k], v); } else out[k] = v; });
    $$("input[type=checkbox][name]", form).forEach((c) => { if (!c.dataset.multi) out[c.name] = c.checked ? 1 : 0; });
    return out;
  }
  async function upload(method, extra, file) {
    const fd = new FormData();
    Object.entries(Object.assign({}, extra, account ? { account } : {})).forEach(([k, v]) => fd.append(k, v));
    fd.append("file", file);
    return call(method, fd);
  }
  function go(section) { history.pushState({}, "", "/portal/" + section); render(section); }

  // ------------------------------------------------------------------ shell
  async function loadContext() {
    try { ctx = await get("portal.context"); } catch (e) { ctx = { accounts: [] }; }
    if (ctx.account) { account = ctx.account.name; try { localStorage.setItem("mp_account", account); } catch (e) { /* ignore */ } }
    const biz = !!ctx.account;
    $("[data-business]", side).hidden = !biz;
    $("[data-nonbusiness]", side).hidden = biz;
    if (biz) {
      const nameEl = $("[data-account-name]", side);
      if (ctx.accounts.length > 1) {
        nameEl.innerHTML = select("switch", ctx.accounts.map((a) => [a.account, a.account_name]), account, 'class="mp-select" aria-label="Account"');
        $("select", nameEl).addEventListener("change", (e) => { account = e.target.value; try { localStorage.setItem("mp_account", account); } catch (x) { /* ignore */ } boot(); });
      } else nameEl.textContent = ctx.account.account_name;
      $$("[data-admin]", side).forEach((a) => { a.hidden = !isAdmin(); });
      $$("[data-developer]", side).forEach((a) => { a.hidden = ctx.account.account_type !== "Developer"; });
      const c = $("[data-count=new_leads]", side);
      if (ctx.counts.new_leads) { c.hidden = false; c.textContent = ctx.counts.new_leads; }
    }
  }
  side.addEventListener("click", (e) => {
    const a = e.target.closest("a[data-s]"); if (!a) return;
    e.preventDefault(); go(a.dataset.s);
  });
  const logout = $("[data-logout]", side);
  if (logout) logout.href = "/api/method/web_logout";
  window.addEventListener("popstate", () => render(location.pathname.replace(/^\/portal\/?/, "") || "overview"));

  async function render(section) {
    section = (section || "overview").split("?")[0];
    const [base, sub] = section.split("/");
    $$("a[data-s]", side).forEach((a) => a.classList.toggle("is-on", a.dataset.s === base));
    root.innerHTML = `<p class="mp-muted">${esc(window.MP.T.loading)}</p>`;
    const fn = SECTIONS[base] || SECTIONS.overview;
    try { await fn(sub); } catch (e) {
      root.innerHTML = `<div class="mp-alert danger">${esc(e.message)}</div>`;
    }
    window.scrollTo(0, 0);
  }

  // ------------------------------------------------------------------ visitor sections
  const SECTIONS = {};
  SECTIONS.overview = async () => {
    const [wish, hist, searches] = await Promise.all([call("visitor.wishlist", {}, { method: "GET" }),
      call("visitor.history", {}, { method: "GET" }), call("visitor.my_searches", {}, { method: "GET" })]);
    let html = head(T.overview, esc((window.MP.user || "")));
    html += `<div class="mp-kpis">${kpi(T.saved, wish.listings.length)}${kpi(T.searches, searches.length)}${kpi(T.history, hist.leads.length)}${kpi(T.viewings, hist.viewings.length)}</div>`;
    if (ctx.account) {
      const e = ent(); const q = e.listings || {};
      html += `<h2 style="font-size:18px;margin:26px 0 10px">${esc(ctx.account.account_name)} ${badge(ctx.account.status)} ${ctx.account.verification_status === "Verified" ? badge("Verified") : ""}</h2>`;
      html += `<div class="mp-kpis">${kpi(T.listings, ctx.counts.live, (q.limit == null ? "∞" : q.used + " / " + q.limit) + " active")}
        ${kpi("Pending review", ctx.counts.pending)}${kpi(T.leads, ctx.counts.new_leads, "new")}${kpi("Featured credits", e.featured_credits)}
        ${kpi("Plan", e.plan_name || "—", e.subscription_status || "")}</div>`;
      if (q.limit != null) html += `<div class="mp-panel" style="margin-bottom:16px"><b>Listing quota</b><div class="estate-bar" style="height:8px;background:var(--mp-canvas);border-radius:99px;margin-top:8px"><div style="height:8px;border-radius:99px;background:var(--mp-teal);width:${Math.min(100, (q.used / Math.max(q.limit, 1)) * 100)}%"></div></div><p class="mp-muted">${q.used} / ${q.limit}</p></div>`;
      html += `<div class="mp-row"><a class="mp-btn mp-btn-primary" href="/portal/listings/new" data-go="listings/new">+ ${esc("New listing")}</a>
        <a class="mp-btn mp-btn-ghost" href="/portal/leads" data-go="leads">${esc(T.leads)}</a>${isAdmin() ? `<a class="mp-btn mp-btn-ghost" href="/portal/billing" data-go="billing">${esc(T.billing)}</a>` : ""}</div>`;
    } else {
      html += `<div class="mp-cta" style="margin-top:24px"><div><h2>${esc(T.business)}</h2><p>List your property, manage leads and promote listings.</p></div>
        <div class="mp-row" style="justify-content:flex-end"><a class="mp-btn mp-btn-primary" href="/portal/business" data-go="business">${esc(T.business)}</a></div></div>`;
    }
    if (wish.listings.length) html += `<h2 style="font-size:18px;margin:26px 0 10px">${esc(T.saved)}</h2><div class="mp-grid">${wish.listings.slice(0, 3).map(window.mpMiniCard).join("")}</div>`;
    root.innerHTML = html;
  };
  root.addEventListener("click", (e) => { const a = e.target.closest("[data-go]"); if (a) { e.preventDefault(); go(a.dataset.go); } });

  SECTIONS.saved = async () => {
    const r = await call("visitor.wishlist", {}, { method: "GET" });
    root.innerHTML = head(T.saved, r.unavailable ? `${r.unavailable} saved properties are no longer available.` : "") +
      (r.listings.length ? `<div class="mp-grid">${r.listings.map(window.mpMiniCard).join("")}</div>` : `<div class="mp-empty">No saved properties yet. Tap the heart on any property to save it.</div>`);
  };
  SECTIONS.recent = async () => {
    const rows = await call("visitor.recent_views", {}, { method: "GET" });
    root.innerHTML = head(T.recent) + (rows.length ? `<div class="mp-grid">${rows.map(window.mpMiniCard).join("")}</div>` : `<div class="mp-empty">Nothing viewed yet.</div>`);
  };
  SECTIONS.searches = async () => {
    const rows = await call("visitor.my_searches", {}, { method: "GET" });
    root.innerHTML = head(T.searches) + table([
      { label: "Name", render: (r) => `<b>${esc(r.search_name)}</b><div class="mp-muted">${esc(r.summary || "")}</div>` },
      { label: "Alerts", render: (r) => select("frequency", ["Daily", "Weekly"], r.frequency, `data-freq="${esc(r.name)}"`) },
      { label: "Active", render: (r) => `<input type="checkbox" data-active="${esc(r.name)}" ${r.is_active ? "checked" : ""}>` },
      { label: "Last alert", render: (r) => esc(dt(r.last_notified_on)) },
      { label: "", render: (r) => { const p = JSON.parse(r.params || "{}"); const q = new URLSearchParams(p); const purpose = p.purpose || "search"; q.delete("purpose"); q.delete("location");
        return `<a class="mp-btn mp-btn-ghost mp-btn-sm" href="/${purpose === "all" ? "search" : purpose}${p.location ? "/" + p.location : ""}?${q}">Open</a> <button class="mp-btn mp-btn-ghost mp-btn-sm" data-del="${esc(r.name)}">Delete</button>`; } },
    ], rows, "No saved searches. Use “Save search” on the results page.");
    root.addEventListener("change", async (e) => {
      if (e.target.dataset.freq) await act(() => call("visitor.update_search", { name: e.target.dataset.freq, frequency: e.target.value }), "Saved");
      if (e.target.dataset.active) await act(() => call("visitor.update_search", { name: e.target.dataset.active, is_active: e.target.checked ? 1 : 0 }), "Saved");
    }, { once: false });
    $$("[data-del]", root).forEach((b) => b.addEventListener("click", async () => { await act(() => call("visitor.update_search", { name: b.dataset.del, delete: 1 })); render("searches"); }));
  };
  SECTIONS.history = async () => {
    const h = await call("visitor.history", {}, { method: "GET" });
    const link = (r) => r.listing_route ? `<a class="mp-link" href="/listing/${esc(r.listing_route)}">${esc(r.listing_title || r.listing)}</a>` : esc(r.listing_title || r.project || "—");
    root.innerHTML = head(T.history) +
      `<h2 style="font-size:17px;margin:18px 0 10px">Enquiries</h2>` + table([{ label: "Date", render: (r) => esc(date(r.creation)) }, { label: "Type", key: "lead_type" }, { label: "Property", render: link }, { label: "Status", render: (r) => badge(r.status) }], h.leads, "No enquiries yet.") +
      `<h2 style="font-size:17px;margin:22px 0 10px">Viewings</h2>` + table([{ label: "When", render: (r) => esc(dt(r.scheduled_on)) }, { label: "Property", render: link }, { label: "Status", render: (r) => badge(r.status) },
        { label: "", render: (r) => ["Requested", "Confirmed", "Rescheduled"].includes(r.status) ? `<button class="mp-btn mp-btn-ghost mp-btn-sm" data-cancel="${esc(r.name)}">Cancel</button>` : "" }], h.viewings, "No viewings yet.") +
      `<h2 style="font-size:17px;margin:22px 0 10px">Rental applications</h2>` + table([{ label: "Date", render: (r) => esc(date(r.creation)) }, { label: "Property", render: link }, { label: "Move in", render: (r) => esc(date(r.move_in_date)) }, { label: "Status", render: (r) => badge(r.status) },
        { label: "", render: (r) => ["Submitted", "Under Review"].includes(r.status) ? `<button class="mp-btn mp-btn-ghost mp-btn-sm" data-withdraw="${esc(r.name)}">Withdraw</button>` : "" }], h.applications, "No applications yet.");
    $$("[data-cancel]", root).forEach((b) => b.addEventListener("click", async () => { await act(() => call("visitor.cancel_viewing", { viewing: b.dataset.cancel }), "Cancelled"); render("history"); }));
    $$("[data-withdraw]", root).forEach((b) => b.addEventListener("click", async () => { await act(() => call("visitor.withdraw_application", { application: b.dataset.withdraw }), "Withdrawn"); render("history"); }));
  };
  SECTIONS.apply = async () => {
    const listing = new URLSearchParams(location.search).get("listing");
    if (!listing) { root.innerHTML = head(T.apply) + `<div class="mp-empty">Open a property for rent and choose “Apply to rent”.</div>`; return; }
    const card = (await call("public.cards", { names: listing }, { method: "GET" }))[0];
    root.innerHTML = head(T.apply, card ? esc(card.title) : "") + `<form class="mp-panel mp-formgrid" data-app>
      ${field("full_name", "Full name", input("full_name", "", "required"))}${field("email", "Email", input("email", window.MP.user, 'type="email"'))}
      ${field("phone", "Phone", input("phone", "", 'type="tel" required'))}${field("occupation", "Occupation", input("occupation"))}
      ${field("employer", "Employer", input("employer"))}${field("move_in_date", "Move-in date", input("move_in_date", "", 'type="date"'))}
      ${field("lease_term_months", "Lease term (months)", input("lease_term_months", 12, 'type="number" min="1"'))}${field("occupants", "Occupants", input("occupants", 1, 'type="number" min="1"'))}
      <label class="mp-checks"><label><input type="checkbox" name="has_pets"> Pets</label></label>
      ${field("message", "Message", '<textarea class="mp-textarea" name="message"></textarea>', true)}
      <div class="wide"><button class="mp-btn mp-btn-primary">Submit application</button></div></form><div data-docs></div>`;
    $("[data-app]", root).addEventListener("submit", async (e) => {
      e.preventDefault();
      const r = await act(() => call("visitor.apply_to_rent", Object.assign({ listing }, formData(e.target))), "Application sent");
      $("[data-app]", root).remove();
      $("[data-docs]", root).innerHTML = `<div class="mp-panel"><b>Add supporting documents (optional)</b><p class="mp-muted">ID, employment letter or bank statement. Only the publisher can see them.</p>
        <div class="mp-row">${select("document_type", ["ID Document", "Employment Letter", "Bank Statement", "Other"], "ID Document")}<input type="file" accept=".pdf,image/*" data-file></div></div>`;
      $("[data-file]", root).addEventListener("change", async (ev) => {
        await act(() => { const fd = new FormData(); fd.append("application", r.application); fd.append("document_type", $("[name=document_type]", root).value); fd.append("file", ev.target.files[0]); return call("visitor.upload_application_document", fd); }, "Uploaded");
        ev.target.value = "";
      });
    });
  };
  SECTIONS.business = async () => {
    root.innerHTML = head(T.business, "Create a publishing account. You start on the free plan.") + `<form class="mp-panel mp-formgrid" data-biz>
      ${field("account_type", "Account type", select("account_type", [["Individual", "Property owner"], ["Broker", "Independent agent"], ["Agency", "Agency"], ["Developer", "Developer"], ["ERP Customer", "thinkNXG Estate ERP customer"]], "Individual"))}
      ${field("account_name", "Display name", input("account_name", "", "required"))}${field("phone", "Phone", input("phone", "", 'type="tel"'))}
      ${field("website", "Website", input("website"))}${field("registration_number", "Commercial registration", input("registration_number"))}
      ${field("license_number", "Brokerage licence", input("license_number"))}
      <div class="wide"><button class="mp-btn mp-btn-primary">Create account</button></div></form>`;
    $("[data-biz]", root).addEventListener("submit", async (e) => {
      e.preventDefault(); const r = await act(() => call("visitor.create_business_account", formData(e.target)), "Account created");
      account = r.account; try { localStorage.setItem("mp_account", account); } catch (x) { /* ignore */ }
      await loadContext(); go("listings");
    });
  };

  // ------------------------------------------------------------------ listings
  let options = null;
  async function opts() { if (!options) options = await call("portal.form_options", {}, { method: "GET" }); return options; }

  SECTIONS.listings = async (sub) => {
    if (sub) return editListing(sub === "new" ? null : sub);
    const rows = await get("portal.my_listings");
    const q = ent().listings || {};
    root.innerHTML = head(T.listings, q.limit == null ? "Unlimited active listings" : `${q.used} of ${q.limit} active listings used`,
      `<a class="mp-btn mp-btn-primary" href="/portal/listings/new" data-go="listings/new">+ New listing</a>`) + table([
      { label: "", render: (r) => `<img class="mp-thumb" src="${esc(r.cover_image || "/assets/thinknxg_estate_marketplace/images/placeholder.svg")}" alt="">` },
      { label: "Listing", render: (r) => `<b>${esc(r.title)}</b><div class="mp-muted">${esc(r.name)} · ${esc(r.location_label || "")}</div>${r.moderation_notes && ["Rejected", "Suspended"].includes(r.status) ? `<div class="mp-alert danger" style="margin-top:6px;padding:6px 8px">${esc(r.moderation_notes)}</div>` : ""}${r.source_system === "thinkNXG Estate ERP" ? '<span class="mp-badge soft">ERP</span>' : ""}` },
      { label: "Price", render: (r) => esc(money(r.price, r.currency)) },
      { label: "Status", render: (r) => badge(r.status) + (r.featured_level ? ' <span class="mp-badge gold">Featured</span>' : "") + (r.off_market_reason ? `<div class="mp-muted">${esc(r.off_market_reason)}</div>` : "") },
      { label: "Expires", render: (r) => esc(date(r.expires_on)) },
      { label: "Views", key: "view_count", num: true }, { label: "Leads", key: "lead_count", num: true },
      { label: "", render: listingActions },
    ], rows, "No listings yet.");
    root.addEventListener("click", listingClick);
  };
  function listingActions(r) {
    const b = (a, l) => `<button class="mp-btn mp-btn-ghost mp-btn-sm" data-la="${a}" data-n="${esc(r.name)}">${l}</button>`;
    const out = [];
    if (r.source_system !== "thinkNXG Estate ERP" && r.status !== "Suspended") out.push(`<a class="mp-btn mp-btn-ghost mp-btn-sm" href="/portal/listings/${esc(r.name)}" data-go="listings/${esc(r.name)}">Edit</a>`);
    if (["Draft", "Rejected", "Unpublished"].includes(r.status)) out.push(b("submit", "Publish"));
    if (["Published", "Expired"].includes(r.status)) out.push(b("renew", "Renew"));
    if (r.status === "Published") { out.push(b("promote", "Promote")); out.push(b("mark_sold", "Sold")); out.push(b("mark_rented", "Rented")); out.push(b("unpublish", "Unpublish")); }
    if (["Draft", "Rejected"].includes(r.status)) out.push(b("delete", "Delete"));
    out.push(`<a class="mp-btn mp-btn-ghost mp-btn-sm" href="/listing/${esc(r.route)}" target="_blank" rel="noopener">View</a>`);
    return `<div class="mp-row" style="gap:4px">${out.join("")}</div>`;
  }
  async function listingClick(e) {
    const b = e.target.closest("[data-la]"); if (!b) return;
    if (b.dataset.la === "promote") { go("promote?listing=" + b.dataset.n); return; }
    if (b.dataset.la === "delete" && !confirm("Delete this draft?")) return;
    const r = await act(() => api("portal.listing_action", { name: b.dataset.n, action: b.dataset.la }), b.dataset.la === "renew" ? "" : "Done");
    if (r && r.payment_required) {
      if (!isAdmin()) { toast("Only an account admin can pay for a renewal."); return; }
      checkout(r.items); return;
    }
    await loadContext(); render("listings");
  }

  async function editListing(name) {
    const o = await opts();
    const d = name ? await get("portal.get_listing", { name }) : { transaction_type: "Rent", currency: o.currencies.includes("OMR") ? "OMR" : o.currencies[0], area_unit: "sqm", hide_exact_location: 1 };
    const cats = o.categories.map((c) => [c.name, c.name]);
    const amen = new Set(d.amenity_list || []);
    const ar = (d.translations || []).find((t) => t.language === "ar") || {};
    root.innerHTML = head(name ? "Edit listing" : "New listing", name ? `${esc(name)} · ${badge(d.status)}` : "Save the details first, then add photos and publish.",
      `<a class="mp-btn mp-btn-ghost" href="/portal/listings" data-go="listings">Back</a>`) +
      `<form class="mp-panel" data-lf><div class="mp-formgrid">
        ${field("title", "Title", input("title", d.title, 'required minlength="10" maxlength="160"'), true)}
        ${field("transaction_type", "Purpose", select("transaction_type", [["Sale", "Sell"], ["Rent", "Rent"], ["Lease", "Lease"]], d.transaction_type))}
        ${field("rental_term", "Rental term", select("rental_term", ["", "Long Term", "Short Term", "Vacation", "Co-Living", "Shared Accommodation"], d.rental_term))}
        ${field("category", "Property type", select("category", cats, d.category, "required"))}
        ${field("completion_status", "Completion", select("completion_status", ["Ready", "Under Construction", "Off-Plan"], d.completion_status))}
        ${field("price", "Price", input("price", d.price, 'type="number" step="0.001" min="0"'))}
        ${field("currency", "Currency", select("currency", o.currencies, d.currency))}
        ${field("price_period", "Price period", select("price_period", ["Total", "Per Year", "Per Month", "Per Week", "Per Night"], d.price_period))}
        <label class="mp-checks"><label><input type="checkbox" name="price_on_request" ${d.price_on_request ? "checked" : ""}> Price on request</label><label><input type="checkbox" name="negotiable" ${d.negotiable ? "checked" : ""}> Negotiable</label></label>
        ${field("service_charge", "Service charge", input("service_charge", d.service_charge, 'type="number" min="0"'))}
        ${field("deposit", "Security deposit", input("deposit", d.deposit, 'type="number" min="0"'))}
        <div class="mp-field mp-ac wide"><label>Location</label><input class="mp-input" data-loc-search value="${esc(d.location || "")}" placeholder="Search area or city" autocomplete="off"><input type="hidden" name="location" value="${esc(d.location || "")}"><div class="mp-ac-list"></div></div>
        ${field("address", "Address (shown only if exact location is public)", input("address", d.address), true)}
        ${field("latitude", "Latitude", input("latitude", d.latitude, 'type="number" step="any"'))}${field("longitude", "Longitude", input("longitude", d.longitude, 'type="number" step="any"'))}
        <label class="mp-checks"><label><input type="checkbox" name="hide_exact_location" ${d.hide_exact_location ? "checked" : ""}> Show approximate area only</label></label>
        ${field("bedrooms", "Bedrooms", input("bedrooms", d.bedrooms, 'type="number" min="0"'))}${field("bathrooms", "Bathrooms", input("bathrooms", d.bathrooms, 'type="number" min="0"'))}
        ${field("built_up_area", "Built-up area", input("built_up_area", d.built_up_area, 'type="number" min="0"'))}${field("plot_area", "Plot area", input("plot_area", d.plot_area, 'type="number" min="0"'))}
        ${field("area_unit", "Area unit", select("area_unit", ["sqm", "sqft"], d.area_unit))}
        ${field("furnishing", "Furnishing", select("furnishing", ["", "Unfurnished", "Semi Furnished", "Fully Furnished"], d.furnishing))}
        ${field("parking_spaces", "Parking spaces", input("parking_spaces", d.parking_spaces, 'type="number" min="0"'))}
        ${field("floor_number", "Floor", input("floor_number", d.floor_number, 'type="number"'))}
        ${field("available_from", "Available from", input("available_from", d.available_from, 'type="date"'))}
        ${field("permit_number", "Advertising permit / licence", input("permit_number", d.permit_number))}
        <div class="wide mp-checks" style="flex-direction:row;flex-wrap:wrap;gap:16px">${[["balcony", "Balcony"], ["swimming_pool", "Swimming pool"], ["garden", "Garden"], ["pet_friendly", "Pet friendly"], ["maid_room", "Maid's room"], ["study_room", "Study"]].map(([k, l]) => `<label><input type="checkbox" name="${k}" ${d[k] ? "checked" : ""}> ${l}</label>`).join("")}</div>
        <div class="wide"><b>Amenities</b><div class="mp-checks" style="flex-direction:row;flex-wrap:wrap;gap:12px;margin-top:8px">${o.amenities.map((a) => `<label><input type="checkbox" data-multi="1" name="amenities" value="${esc(a.name)}" ${amen.has(a.name) ? "checked" : ""}> ${esc(a.name)}</label>`).join("")}</div></div>
        ${field("description", "Description", `<textarea class="mp-textarea" name="description" rows="7">${esc((d.description || "").replace(/<[^>]+>/g, ""))}</textarea>`, true)}
        ${field("video_urls", "Video links (one per line, https)", `<textarea class="mp-textarea" name="video_urls" rows="2">${esc(d.video_urls || "")}</textarea>`, true)}
        ${field("virtual_tour_url", "Virtual tour link", input("virtual_tour_url", d.virtual_tour_url), true)}
        ${field("ar_title", "Arabic title (optional)", input("ar_title", ar.title, 'dir="rtl"'), true)}
        ${field("ar_description", "Arabic description (optional)", `<textarea class="mp-textarea" name="ar_description" dir="rtl" rows="4">${esc((ar.description || "").replace(/<[^>]+>/g, ""))}</textarea>`, true)}
      </div><div class="mp-row" style="margin-top:16px"><button class="mp-btn mp-btn-primary" type="submit">Save</button>${name && ["Draft", "Rejected", "Unpublished", "Expired"].includes(d.status) ? '<button class="mp-btn mp-btn-navy" type="button" data-submit>Save and publish</button>' : ""}</div></form>` +
      (name ? `<div class="mp-panel" style="margin-top:16px"><b>Photos</b> <span class="mp-muted">(${(d.images || []).length} / ${ent().max_media_per_listing})</span>
        <div class="mp-photos" style="margin-top:10px">${(d.images || []).map((i) => `<div class="mp-photo${i.is_cover ? " is-cover" : ""}" data-img="${esc(i.name)}"><img src="${esc(i.thumbnail || i.image)}" alt=""><div class="tools"><button type="button" data-cover>★</button><button type="button" data-left>‹</button><button type="button" data-right>›</button><button type="button" data-rm>✕</button></div></div>`).join("")}</div>
        <label class="mp-drop" style="display:block;margin-top:12px" data-drop>Drop photos here or click to choose<input type="file" accept="image/*" multiple hidden data-photos></label></div>
        <div class="mp-panel" style="margin-top:16px"><b>Private documents</b><p class="mp-muted">Title deed, permit or authorization letter. Seen only by your team and the marketplace moderators.</p>
        <div class="mp-row">${select("document_type", ["Title Deed", "Permit", "Authorization Letter", "Other"], "Title Deed")}<input type="file" accept=".pdf,image/*" data-doc></div>
        <ul>${(d.documents || []).map((x) => `<li>${esc(x.document_type)}</li>`).join("")}</ul></div>` : "");
    // location autocomplete
    const locIn = $("[data-loc-search]", root), locList = $(".mp-ac-list", locIn.parentNode), locVal = $("[name=location]", root);
    let t;
    locIn.addEventListener("input", () => { clearTimeout(t); locVal.value = ""; t = setTimeout(async () => {
      const rows = await call("portal.location_search", { term: locIn.value }, { method: "GET" });
      locList.innerHTML = rows.map((r) => `<div class="mp-ac-item" data-v="${esc(r.name)}" data-l="${esc(r.display_path)}"><span>${esc(r.display_path)}</span><small>${esc(r.location_type)}</small></div>`).join("");
      locList.classList.add("is-open"); }, 200); });
    locList.addEventListener("mousedown", (e) => { const it = e.target.closest("[data-v]"); if (!it) return; e.preventDefault(); locVal.value = it.dataset.v; locIn.value = it.dataset.l; locList.classList.remove("is-open"); });
    const form = $("[data-lf]", root);
    async function save(publish) {
      if (!locVal.value) { toast("Choose a location from the list."); return null; }
      const data = formData(form);
      data.amenities = [].concat(data.amenities || []);
      data.translations = (data.ar_title || data.ar_description) ? [{ language: "ar", title: data.ar_title, description: data.ar_description }] : [];
      delete data.ar_title; delete data.ar_description;
      const r = await act(() => api("portal.save_listing", { data, name: name || "" }), "Saved");
      if (publish) { await act(() => api("portal.listing_action", { name: r.name, action: "submit" }), "Submitted"); await loadContext(); go("listings"); return r; }
      if (!name) go("listings/" + r.name); else render("listings/" + name);
      return r;
    }
    form.addEventListener("submit", (e) => { e.preventDefault(); if (form.reportValidity()) save(false); });
    const sub = $("[data-submit]", root); if (sub) sub.addEventListener("click", () => form.reportValidity() && save(true));
    if (!name) return;
    const photos = $("[data-photos]", root), drop = $("[data-drop]", root);
    async function send(files) {
      for (const f of files) { await act(() => upload("portal.upload_image", { listing: name }, f)); }
      toast("Photos uploaded"); render("listings/" + name);
    }
    photos.addEventListener("change", () => send(Array.from(photos.files)));
    ["dragover", "dragenter"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("is-over"); }));
    ["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, () => drop.classList.remove("is-over")));
    drop.addEventListener("drop", (e) => { e.preventDefault(); send(Array.from(e.dataTransfer.files)); });
    $$(".mp-photo", root).forEach((p) => p.addEventListener("click", async (e) => {
      const order = $$(".mp-photo", root).map((x) => x.dataset.img);
      const i = order.indexOf(p.dataset.img); let cover = null;
      if (e.target.closest("[data-rm]")) order.splice(i, 1);
      else if (e.target.closest("[data-left]") && i > 0) [order[i - 1], order[i]] = [order[i], order[i - 1]];
      else if (e.target.closest("[data-right]") && i < order.length - 1) [order[i + 1], order[i]] = [order[i], order[i + 1]];
      else if (e.target.closest("[data-cover]")) cover = p.dataset.img;
      else return;
      if (!cover) { const c = $(".mp-photo.is-cover", root); cover = c && order.includes(c.dataset.img) ? c.dataset.img : null; }
      await act(() => api("portal.update_images", { listing: name, order, cover: cover || "" }));
      render("listings/" + name);
    }));
    $("[data-doc]", root).addEventListener("change", async (e) => {
      await act(() => upload("portal.upload_document", { listing: name, document_type: $("[name=document_type]", root).value }, e.target.files[0]), "Document added");
      render("listings/" + name);
    });
  }

  // ------------------------------------------------------------------ leads, viewings, applications
  SECTIONS.leads = async () => {
    const rows = await get("portal.my_leads");
    const team = isAdmin() ? await get("portal.team") : { agents: [] };
    const limited = rows.some((r) => r.contact_limited);
    root.innerHTML = head(T.leads, limited ? `Contact details are partly hidden on your plan. <a class="mp-link" href="/portal/billing" data-go="billing">Upgrade to see them in full.</a>` : "") + table([
      { label: "Received", render: (r) => esc(dt(r.creation)) },
      { label: "From", render: (r) => `<b>${esc(r.full_name)}</b><div class="mp-muted">${esc(r.email || "")} ${esc(r.phone || "")}</div>` },
      { label: "Type", key: "lead_type" },
      { label: "Property", render: (r) => esc(r.listing_title || r.project || "—") },
      { label: "Message", render: (r) => `<div style="max-width:280px">${esc(r.message || "")}</div>${r.preferred_date ? `<div class="mp-muted">${esc(r.preferred_date)} ${esc(r.preferred_time || "")}</div>` : ""}` },
      { label: "Status", render: (r) => select("status", ["New", "Contacted", "Qualified", "Viewing Scheduled", "Negotiation", "Won", "Lost", "Spam"], r.status, `data-lead="${esc(r.name)}"`) },
      { label: "Agent", render: (r) => isAdmin() ? select("agent", [["", "—"]].concat(team.agents.filter((a) => a.is_active).map((a) => [a.name, a.full_name])), r.agent, `data-assign="${esc(r.name)}"`) : esc(r.agent || "—") },
      { label: "ERP", render: (r) => r.erp_sync_status && r.erp_sync_status !== "Not Applicable" ? badge(r.erp_sync_status === "Synced" ? "Delivered" : r.erp_sync_status) : "" },
    ], rows, "No leads yet.");
    root.addEventListener("change", async (e) => {
      if (e.target.dataset.lead) await act(() => api("portal.update_lead", { name: e.target.dataset.lead, status: e.target.value }), "Updated");
      if (e.target.dataset.assign) await act(() => api("portal.assign_lead", { name: e.target.dataset.assign, agent: e.target.value }), "Assigned");
    });
  };
  SECTIONS.viewings = async () => {
    const rows = await get("portal.my_viewings");
    root.innerHTML = head(T.viewings) + table([
      { label: "When", render: (r) => esc(dt(r.scheduled_on)) }, { label: "Listing", key: "listing" }, { label: "Mode", key: "mode" },
      { label: "Status", render: (r) => badge(r.status) },
      { label: "", render: (r) => `<div class="mp-row" style="gap:4px">${["Confirmed", "Completed", "No Show", "Cancelled"].map((s) => `<button class="mp-btn mp-btn-ghost mp-btn-sm" data-v="${esc(r.name)}" data-st="${s}">${s}</button>`).join("")}</div>` },
    ], rows, "No viewing requests yet.");
    $$("[data-st]", root).forEach((b) => b.addEventListener("click", async () => { await act(() => api("portal.update_viewing", { name: b.dataset.v, status: b.dataset.st }), "Updated"); render("viewings"); }));
  };
  SECTIONS.applications = async () => {
    const rows = await get("portal.my_applications");
    root.innerHTML = head(T.applications) + table([
      { label: "Received", render: (r) => esc(date(r.creation)) }, { label: "Applicant", render: (r) => `<b>${esc(r.full_name)}</b><div class="mp-muted">${esc(r.email || "")} ${esc(r.phone || "")}</div>` },
      { label: "Listing", key: "listing" }, { label: "Move in", render: (r) => esc(date(r.move_in_date)) }, { label: "Term", render: (r) => esc(r.lease_term_months + " mo") },
      { label: "Status", render: (r) => select("status", ["Submitted", "Under Review", "Approved", "Rejected"], r.status, `data-app="${esc(r.name)}"`) },
    ], rows, "No rental applications yet.");
    root.addEventListener("change", async (e) => { if (e.target.dataset.app) await act(() => api("portal.decide_application", { name: e.target.dataset.app, status: e.target.value }), "Updated"); });
  };

  // ------------------------------------------------------------------ analytics
  SECTIONS.analytics = async () => {
    const days = new URLSearchParams(location.search).get("days") || 30;
    const a = await get("portal.analytics_summary", { days });
    const t = a.totals;
    const max = Math.max(1, ...a.series.map((s) => s.views || 0));
    root.innerHTML = head(T.analytics, `Last ${days} days` + (a.limited ? " · basic analytics on your plan" : ""),
      select("days", [[7, "7 days"], [30, "30 days"], [90, "90 days"]], days, "data-days")) +
      `<div class="mp-kpis">${kpi("Search impressions", t.impressions)}${kpi("Page views", t.views)}${kpi("Leads", t.leads)}${kpi("Conversion", t.conversion + "%")}
        ${kpi("WhatsApp clicks", t.whatsapp_clicks)}${kpi("Calls", t.call_clicks)}${kpi("Saved", t.wishlist_adds)}${kpi("Shares", t.shares)}</div>
      <div class="mp-panel"><b>Daily views</b><div class="mp-bars">${a.series.map((s) => `<div style="height:${(s.views / max) * 100}%" data-tip="${esc(s.stat_date)}: ${s.views} views, ${s.leads} leads"></div>`).join("") || '<span class="mp-muted">No data yet.</span>'}</div></div>
      <h2 style="font-size:17px;margin:22px 0 10px">Top listings</h2>` + table([
        { label: "Listing", render: (r) => esc(r.title) }, { label: "Impressions", key: "impressions", num: true }, { label: "Views", key: "views", num: true },
        { label: "Leads", key: "leads", num: true }, { label: "WhatsApp", key: "whatsapp_clicks", num: true }, { label: "Conversion", render: (r) => esc(r.conversion + "%"), num: true }], a.top, "No activity yet.") +
      (a.agents ? `<h2 style="font-size:17px;margin:22px 0 10px">Agents</h2>` + table([{ label: "Agent", key: "full_name" }, { label: "Live listings", key: "listings", num: true }, { label: "Leads", key: "leads", num: true }, { label: "Won", key: "won", num: true }, { label: "Viewings", key: "viewings", num: true }], a.agents) : "");
    $("[data-days]", root).addEventListener("change", (e) => { history.replaceState({}, "", "/portal/analytics?days=" + e.target.value); render("analytics"); });
  };

  // ------------------------------------------------------------------ promote
  SECTIONS.promote = async () => {
    const [o, listings] = await Promise.all([get("portal.promotion_options"), get("portal.my_listings", { status: "Published" })]);
    const pre = new URLSearchParams(location.search).get("listing") || "";
    const listingPk = o.packages.filter((p) => !/Agent|Agency|Developer|Project/.test(p.placement));
    root.innerHTML = head(T.promote, `You have <b>${o.credits}</b> featured credits.`) +
      `<form class="mp-panel mp-formgrid" data-promo>
        ${field("subject", "Listing", select("subject", listings.map((l) => [l.name, l.title]), pre, "required"))}
        ${field("package", "Placement", select("package", listingPk.map((p) => [p.name, `${p.placement} · ${p.duration_days} days · ${money(p.price, p.currency)}${p.credits_cost ? " or " + p.credits_cost + " credits" : ""}`]), ""))}
        <div class="wide mp-row"><button class="mp-btn mp-btn-primary" type="button" data-credits>Use credits</button>${isAdmin() ? '<button class="mp-btn mp-btn-navy" type="button" data-pay>Pay now</button>' : ""}</div></form>
      ${isAdmin() ? `<h2 style="font-size:17px;margin:22px 0 10px">Buy credits</h2><div class="mp-grid-4">${o.credit_packs.map((c) => `<div class="mp-panel"><b>${esc(c.pack_name)}</b><div class="mp-price" style="margin:6px 0">${esc(money(c.price, c.currency))}</div><button class="mp-btn mp-btn-ghost mp-btn-sm" data-pack="${esc(c.name)}">Buy</button></div>`).join("")}</div>` : ""}
      <h2 style="font-size:17px;margin:22px 0 10px">Promotions</h2>` + table([
        { label: "Subject", key: "subject" }, { label: "Placement", key: "placement" }, { label: "Status", render: (r) => badge(r.status) },
        { label: "From", render: (r) => esc(date(r.start_on)) }, { label: "Until", render: (r) => esc(date(r.end_on)) },
        { label: "Impressions", key: "impressions", num: true }, { label: "Clicks", key: "clicks", num: true }, { label: "Leads", key: "leads", num: true }], o.promotions, "No promotions yet.") +
      `<h2 style="font-size:17px;margin:22px 0 10px">Credit history</h2>` + table([{ label: "Date", render: (r) => esc(dt(r.posting_date)) }, { label: "Type", key: "entry_type" }, { label: "Credits", key: "credits", num: true }, { label: "Expires", render: (r) => esc(date(r.expires_on)) }, { label: "Note", key: "remarks" }], o.ledger, "No credits yet.");
    const f = $("[data-promo]", root);
    $("[data-credits]", root).addEventListener("click", async () => { const d = formData(f); await act(() => api("portal.promote_with_credits", { subject_type: "Marketplace Property Listing", subject: d.subject, package: d.package }), "Promotion active"); render("promote"); });
    const pay = $("[data-pay]", root);
    if (pay) pay.addEventListener("click", async () => { const d = formData(f); checkout([{ item_type: "Promotion Package", package: d.package, subject_type: "Marketplace Property Listing", subject: d.subject }]); });
    $$("[data-pack]", root).forEach((b) => b.addEventListener("click", () => checkout([{ item_type: "Credit Pack", credit_pack: b.dataset.pack }])));
  };

  // ------------------------------------------------------------------ billing and checkout
  let afterPay = "billing";
  async function checkout(items, coupon) {
    afterPay = items.some((i) => i.item_type === "Listing Renewal") ? "listings" : "billing";
    const q = await act(() => api("billing.quote", { items, coupon: coupon || "" }));
    const m = modal(`<div class="mp-modal-head"><h3>Checkout</h3><button class="mp-iconbtn" data-close>×</button></div>
      ${table([{ label: "Item", key: "description" }, { label: "Amount", render: (r) => esc(money(r.amount, q.currency)), num: true }], q.items)}
      <div class="mp-specs" style="margin-top:10px"><div><span>Subtotal</span><b>${esc(money(q.subtotal, q.currency))}</b></div>
      ${q.discount ? `<div><span>Discount</span><b>− ${esc(money(q.discount, q.currency))}</b></div>` : ""}
      ${q.tax_label ? `<div><span>${esc(q.tax_label)} ${q.tax_rate ? q.tax_rate + "%" : ""}</span><b>${esc(money(q.tax, q.currency))}</b></div>` : ""}
      <div><span><b>Total</b></span><b>${esc(money(q.total, q.currency))}</b></div></div>
      <div class="mp-row" style="margin-top:12px"><input class="mp-input" placeholder="Coupon code" data-coupon value="${esc(coupon || "")}" style="max-width:200px"><button class="mp-btn mp-btn-ghost mp-btn-sm" data-apply>Apply</button></div>
      <div style="margin-top:12px">${q.gateways.length ? select("gateway", q.gateways.map((g) => [g.name, g.name + (g.test_mode ? " (test)" : "")]), q.gateways[0].name, "data-gw") : '<div class="mp-alert warn">No online payment method accepts this currency yet. Our team will contact you to complete the order.</div>'}</div>
      <button class="mp-btn mp-btn-primary mp-btn-block" style="margin-top:14px" data-pay>${q.total > 0 ? "Pay " + esc(money(q.total, q.currency)) : "Confirm"}</button><div data-out></div>`);
    $("[data-apply]", m).addEventListener("click", () => { m.remove(); checkout(items, $("[data-coupon]", m).value); });
    $("[data-pay]", m).addEventListener("click", async () => {
      const gw = $("[data-gw]", m);
      const r = await act(() => api("billing.checkout", { items, coupon: $("[data-coupon]", m).value, gateway: gw ? gw.value : "" }));
      handlePayment(r, m);
    });
  }
  window.mpCheckout = checkout;
  function handlePayment(r, m) {
    const out = m ? $("[data-out]", m) : root;
    if (r.status === "Paid" || r.redirect && r.status === "Paid") { toast("Paid"); if (m) m.remove(); loadContext().then(() => render(afterPay)); return; }
    if (r.redirect) { location.href = r.redirect; return; }
    if (r.razorpay) {
      const s = document.createElement("script"); s.src = "https://checkout.razorpay.com/v1/checkout.js";
      s.onload = () => { const rz = new window.Razorpay(Object.assign({}, r.razorpay, { handler: async (resp) => {
        const done = await act(() => call("billing.confirm_payment", Object.assign({ payment: r.payment }, resp)));
        toast(done.status === "Succeeded" ? "Payment received" : "Payment " + done.status); if (m) m.remove(); loadContext().then(() => render(afterPay)); } })); rz.open(); };
      document.body.appendChild(s); return;
    }
    if (r.instructions) { out.innerHTML = `<div class="mp-alert warn" style="margin-top:12px"><b>Reference: ${esc(r.reference)}</b><div>${r.instructions}</div></div>`; return; }
    if (r.message) out.innerHTML = `<div class="mp-alert warn" style="margin-top:12px">${esc(r.message)}</div>`;
  }

  SECTIONS.billing = async () => {
    const b = await get("billing.billing_overview");
    const s = b.subscription || {};
    const e = b.entitlements; const q = e.listings || {};
    const pre = new URLSearchParams(location.search);
    let cycle = pre.get("cycle") || s.billing_cycle || "Monthly"; if (!["Monthly", "Quarterly", "Annual"].includes(cycle)) cycle = "Monthly";
    root.innerHTML = head(T.billing) + `<div class="mp-kpis">${kpi("Plan", e.plan_name || "—", s.status || "")}${kpi("Renews / ends", date(s.current_period_end))}
      ${kpi("Active listings", q.limit == null ? q.used + " / ∞" : q.used + " / " + q.limit)}${kpi("Featured credits", e.featured_credits)}${kpi("Agents", e.max_agents)}</div>
      ${s.status === "Grace" ? '<div class="mp-alert danger">Your renewal is unpaid. Pay the open order below to keep your plan.</div>' : ""}
      ${s.cancel_at_period_end ? `<div class="mp-alert warn">Your plan ends on ${esc(date(s.current_period_end))}. <button class="mp-btn mp-btn-ghost mp-btn-sm" data-resume>Keep my plan</button></div>` : ""}
      ${s.scheduled_plan ? `<div class="mp-alert warn">Changing to ${esc(s.scheduled_plan)} on ${esc(date(s.current_period_end))}.</div>` : ""}
      <div class="mp-row" style="margin:18px 0 12px"><h2 style="font-size:18px">Plans</h2><span class="mp-spacer"></span>${select("cycle", ["Monthly", "Quarterly", "Annual"], cycle, "data-cycle")}</div>
      <div class="mp-plans">${b.plans.map((p) => { const price = p.is_free ? "Free" : money(cycle === "Annual" ? p.price_annual : cycle === "Quarterly" ? p.price_quarterly : p.price_monthly, p.currency);
        const current = p.name === e.plan;
        return `<div class="mp-plan${current ? " is-highlight" : ""}"><h3>${esc(p.plan_name)}</h3><div class="mp-plan-price">${esc(price)}</div><ul>${(p.features || []).slice(0, 5).map((f) => `<li>✓ ${esc(f)}</li>`).join("")}</ul>
        ${current ? '<span class="mp-badge ok">Current plan</span>' : `<button class="mp-btn mp-btn-primary" data-plan="${esc(p.name)}">${p.trial_days ? "Start free trial" : "Choose"}</button>`}</div>`; }).join("")}</div>
      ${s.billing_cycle && s.billing_cycle !== "Free" && !s.cancel_at_period_end ? '<button class="mp-btn mp-btn-ghost mp-btn-sm" style="margin-top:12px" data-cancel>Cancel at the end of the period</button>' : ""}
      <h2 style="font-size:17px;margin:24px 0 10px">Orders</h2>` + table([{ label: "Order", key: "name" }, { label: "Date", render: (r) => esc(date(r.creation)) }, { label: "Type", key: "order_type" },
        { label: "Total", render: (r) => esc(money(r.grand_total, r.currency)), num: true }, { label: "Status", render: (r) => badge(r.status) },
        { label: "", render: (r) => ["Pending Payment", "Failed"].includes(r.status) ? `<button class="mp-btn mp-btn-primary mp-btn-sm" data-payorder="${esc(r.name)}">Pay</button>` : "" }], b.orders, "No orders yet.") +
      `<h2 style="font-size:17px;margin:24px 0 10px">Invoices</h2>` + table([{ label: "Invoice", key: "name" }, { label: "Date", render: (r) => esc(date(r.invoice_date)) },
        { label: "Total", render: (r) => esc(money(r.grand_total, r.currency)), num: true }, { label: "Status", render: (r) => badge(r.status) },
        { label: "", render: (r) => `<button class="mp-btn mp-btn-ghost mp-btn-sm" data-inv="${esc(r.name)}">View</button>` }], b.invoices, "No invoices yet.");
    $("[data-cycle]", root).addEventListener("change", (ev) => { history.replaceState({}, "", "/portal/billing?cycle=" + ev.target.value); render("billing"); });
    $$("[data-plan]", root).forEach((btn) => btn.addEventListener("click", async () => {
      const r = await act(() => api("billing.change_plan", { plan: btn.dataset.plan, billing_cycle: cycle }));
      if (r.scheduled) { toast("Plan change scheduled for " + r.effective); render("billing"); return; }
      if (r.subscription) { toast(r.trial ? "Trial started" : "Plan changed"); await loadContext(); render("billing"); return; }
      handlePayment(r, null);
    }));
    const c = $("[data-cancel]", root); if (c) c.addEventListener("click", async () => { if (confirm("Cancel at the end of the current period?")) { await act(() => api("billing.cancel_subscription"), "Cancelled"); render("billing"); } });
    const rs = $("[data-resume]", root); if (rs) rs.addEventListener("click", async () => { await act(() => api("billing.resume_subscription"), "Your plan continues"); render("billing"); });
    $$("[data-payorder]", root).forEach((btn) => btn.addEventListener("click", async () => { const r = await act(() => api("billing.pay_order", { order: btn.dataset.payorder })); handlePayment(r, null); }));
    $$("[data-inv]", root).forEach((btn) => btn.addEventListener("click", async () => {
      const html = await get("billing.invoice_html", { invoice: btn.dataset.inv });
      const m = modal(`<div class="mp-modal-head"><h3>${esc(btn.dataset.inv)}</h3><span><button class="mp-btn mp-btn-ghost mp-btn-sm" data-print>Print</button> <button class="mp-iconbtn" data-close>×</button></span></div><div data-inv-body>${html}</div>`);
      $("[data-print]", m).addEventListener("click", () => { const w = window.open("", "_blank"); w.document.write($("[data-inv-body]", m).innerHTML); w.document.close(); w.print(); });
    }));
    if (pre.get("plan") && !b.plans.some((p) => p.name === e.plan && p.name === pre.get("plan"))) {
      const btn = $(`[data-plan="${pre.get("plan")}"]`, root); if (btn) btn.scrollIntoView({ block: "center" });
    }
  };

  // ------------------------------------------------------------------ team
  SECTIONS.team = async () => {
    const t = await get("portal.team");
    root.innerHTML = head(T.team, `${t.agents.filter((a) => a.is_active).length} of ${ent().max_agents} agents`) + table([
      { label: "Agent", render: (r) => `<b>${esc(r.full_name)}</b><div class="mp-muted">${esc(r.email || "")}</div>` }, { label: "Phone", key: "phone" },
      { label: "Designation", key: "designation" }, { label: "Active", render: (r) => r.is_active ? "✓" : "—" }, { label: "Verified", render: (r) => badge(r.verification_status) },
      { label: "Rotation", render: (r) => `<input type="checkbox" data-rot="${esc(r.name)}" ${r.in_lead_rotation ? "checked" : ""}>` },
      { label: "", render: (r) => r.user && r.user !== window.MP.user ? `<button class="mp-btn mp-btn-ghost mp-btn-sm" data-remove="${esc(r.user)}">Remove</button>` : "" }], t.agents) +
      `<form class="mp-panel mp-formgrid" style="margin-top:16px" data-invite><b class="wide">Invite a team member</b>
        ${field("full_name", "Full name", input("full_name", "", "required"))}${field("email", "Email", input("email", "", 'type="email" required'))}
        ${field("phone", "Phone", input("phone"))}${field("member_role", "Role", select("member_role", ["Agent", "Admin", "Viewer"], "Agent"))}
        ${field("designation", "Designation", input("designation"))}${field("branch", "Branch", select("branch", [["", "—"]].concat(t.branches.map((b) => [b.name, b.branch_name])), ""))}
        <div class="wide"><button class="mp-btn mp-btn-primary">Send invitation</button></div></form>
      <h2 style="font-size:17px;margin:24px 0 10px">Branches</h2>` + table([{ label: "Branch", key: "branch_name" }, { label: "Address", key: "address" }, { label: "Phone", key: "phone" }, { label: "Head office", render: (r) => r.is_head_office ? "✓" : "" }], t.branches, "No branches.") +
      `<form class="mp-panel mp-formgrid" style="margin-top:12px" data-branch>${field("branch_name", "Branch name", input("branch_name", "", "required"))}${field("address", "Address", input("address"))}${field("phone", "Phone", input("phone"))}<div><button class="mp-btn mp-btn-ghost">Add branch</button></div></form>`;
    $("[data-invite]", root).addEventListener("submit", async (e) => { e.preventDefault(); await act(() => api("portal.invite", formData(e.target)), "Invitation sent"); render("team"); });
    $("[data-branch]", root).addEventListener("submit", async (e) => { e.preventDefault(); await act(() => api("portal.save_branch", { data: formData(e.target) }), "Branch added"); render("team"); });
    $$("[data-remove]", root).forEach((b) => b.addEventListener("click", async () => { if (confirm("Remove this member?")) { await act(() => api("portal.remove_team_member", { user: b.dataset.remove }), "Removed"); render("team"); } }));
    $$("[data-rot]", root).forEach((c) => c.addEventListener("change", () => act(() => api("portal.save_agent", { name: c.dataset.rot, data: { in_lead_rotation: c.checked ? 1 : 0 } }), "Saved")));
  };

  // ------------------------------------------------------------------ developer projects
  SECTIONS.projects = async (sub) => {
    if (sub) return editProject(sub === "new" ? null : sub);
    const rows = await get("portal.my_projects");
    root.innerHTML = head(T.projects, "", `<a class="mp-btn mp-btn-primary" href="/portal/projects/new" data-go="projects/new">+ New project</a>`) + table([
      { label: "", render: (r) => `<img class="mp-thumb" src="${esc(r.cover_image || "/assets/thinknxg_estate_marketplace/images/placeholder.svg")}" alt="">` },
      { label: "Project", render: (r) => `<b>${esc(r.project_name)}</b><div class="mp-muted">${esc(r.location_label || "")}</div>` },
      { label: "Stage", key: "project_status" }, { label: "Status", render: (r) => badge(r.status) + (r.moderation_notes ? `<div class="mp-muted">${esc(r.moderation_notes)}</div>` : "") },
      { label: "", render: (r) => `<a class="mp-btn mp-btn-ghost mp-btn-sm" href="/portal/projects/${esc(r.name)}" data-go="projects/${esc(r.name)}">Edit</a>${r.is_public ? ` <a class="mp-btn mp-btn-ghost mp-btn-sm" href="/project/${esc(r.route)}" target="_blank">View</a>` : ""}` }], rows, "No projects yet.");
  };
  async function editProject(name) {
    const o = await opts();
    const d = name ? await get("portal.get_project", { name }) : { currency: o.currencies.includes("OMR") ? "OMR" : o.currencies[0], project_status: "Launched", unit_types: [] };
    const amen = new Set((d.amenities || []).map((a) => a.amenity));
    const unitRow = (u) => `<div class="mp-formgrid" data-unit style="border-top:1px dashed var(--mp-line);padding-top:10px">${select("u_category", o.categories.map((c) => [c.name, c.name]), u.category)}${input("u_bedrooms", u.bedrooms, 'type="number" placeholder="Beds"')}${input("u_area_from", u.area_from, 'type="number" placeholder="Area from"')}${input("u_area_to", u.area_to, 'type="number" placeholder="Area to"')}${input("u_price_from", u.price_from, 'type="number" placeholder="Price from"')}${input("u_available_units", u.available_units, 'type="number" placeholder="Available"')}</div>`;
    root.innerHTML = head(name ? "Edit project" : "New project", name ? badge(d.status) : "", `<a class="mp-btn mp-btn-ghost" href="/portal/projects" data-go="projects">Back</a>`) +
      `<form class="mp-panel" data-pf><div class="mp-formgrid">
        ${field("project_name", "Project name", input("project_name", d.project_name, "required"), true)}
        ${field("project_status", "Stage", select("project_status", ["Upcoming", "Launched", "Under Construction", "Completed"], d.project_status))}
        <div class="mp-field mp-ac"><label>Location</label><input class="mp-input" data-loc-search value="${esc(d.location_label || d.location || "")}" autocomplete="off"><input type="hidden" name="location" value="${esc(d.location || "")}"><div class="mp-ac-list"></div></div>
        ${field("starting_price", "Starting price", input("starting_price", d.starting_price, 'type="number" min="0"'))}${field("currency", "Currency", select("currency", o.currencies, d.currency))}
        ${field("launch_date", "Launch", input("launch_date", d.launch_date, 'type="date"'))}${field("handover_date", "Handover", input("handover_date", d.handover_date, 'type="date"'))}
        ${field("total_units", "Total units", input("total_units", d.total_units, 'type="number"'))}${field("available_units", "Available units", input("available_units", d.available_units, 'type="number"'))}
        ${field("payment_plan", "Payment plan", `<textarea class="mp-textarea" name="payment_plan">${esc(d.payment_plan || "")}</textarea>`, true)}
        ${field("description", "Description", `<textarea class="mp-textarea" name="description" rows="6">${esc((d.description || "").replace(/<[^>]+>/g, ""))}</textarea>`, true)}
        <div class="wide"><b>Amenities</b><div class="mp-checks" style="flex-direction:row;flex-wrap:wrap;gap:12px;margin-top:8px">${o.amenities.map((a) => `<label><input type="checkbox" data-multi="1" name="amenities" value="${esc(a.name)}" ${amen.has(a.name) ? "checked" : ""}> ${esc(a.name)}</label>`).join("")}</div></div>
        <div class="wide"><b>Unit types</b><div data-units>${(d.unit_types || []).map(unitRow).join("")}</div><button type="button" class="mp-btn mp-btn-ghost mp-btn-sm" data-addunit style="margin-top:8px">+ Unit type</button></div>
      </div><div class="mp-row" style="margin-top:14px"><button class="mp-btn mp-btn-primary">Save</button>${name && ["Draft", "Rejected"].includes(d.status) ? '<button type="button" class="mp-btn mp-btn-navy" data-submitp>Save and send for review</button>' : ""}</div></form>` +
      (name ? `<div class="mp-panel" style="margin-top:16px"><b>Photos</b><div class="mp-photos" style="margin-top:10px">${(d.images || []).map((i) => `<div class="mp-photo${i.is_cover ? " is-cover" : ""}"><img src="${esc(i.thumbnail || i.image)}" alt=""></div>`).join("")}</div>
        <label class="mp-drop" style="display:block;margin-top:12px">Add photos<input type="file" accept="image/*" multiple hidden data-photos></label></div>` : "");
    const locIn = $("[data-loc-search]", root), locList = $(".mp-ac-list", locIn.parentNode), locVal = $("[name=location]", root);
    let tm; locIn.addEventListener("input", () => { clearTimeout(tm); tm = setTimeout(async () => { const rows = await call("portal.location_search", { term: locIn.value }, { method: "GET" });
      locList.innerHTML = rows.map((r) => `<div class="mp-ac-item" data-v="${esc(r.name)}" data-l="${esc(r.display_path)}">${esc(r.display_path)}</div>`).join(""); locList.classList.add("is-open"); }, 200); });
    locList.addEventListener("mousedown", (e) => { const it = e.target.closest("[data-v]"); if (!it) return; e.preventDefault(); locVal.value = it.dataset.v; locIn.value = it.dataset.l; locList.classList.remove("is-open"); });
    $("[data-addunit]", root).addEventListener("click", () => $("[data-units]", root).insertAdjacentHTML("beforeend", unitRow({})));
    const form = $("[data-pf]", root);
    async function save(submit) {
      const data = formData(form);
      data.amenities = [].concat(data.amenities || []);
      data.unit_types = $$("[data-unit]", root).map((u) => ({ category: $("[name=u_category]", u).value, bedrooms: $("[name=u_bedrooms]", u).value, area_from: $("[name=u_area_from]", u).value,
        area_to: $("[name=u_area_to]", u).value, price_from: $("[name=u_price_from]", u).value, available_units: $("[name=u_available_units]", u).value }));
      Object.keys(data).filter((k) => k.startsWith("u_")).forEach((k) => delete data[k]);
      const r = await act(() => api("portal.save_project", { data, name: name || "", submit: submit ? 1 : 0 }), "Saved");
      go("projects/" + r.name);
    }
    form.addEventListener("submit", (e) => { e.preventDefault(); save(false); });
    const sp = $("[data-submitp]", root); if (sp) sp.addEventListener("click", () => save(true));
    const ph = $("[data-photos]", root);
    if (ph) ph.addEventListener("change", async () => { for (const f of ph.files) await act(() => upload("portal.upload_image", { listing: name, doctype: "Marketplace Project" }, f)); toast("Uploaded"); render("projects/" + name); });
  }

  // ------------------------------------------------------------------ verification
  SECTIONS.verification = async () => {
    const [reqs, team, listings] = await Promise.all([get("portal.my_verifications"), get("portal.team"), get("portal.my_listings", { status: "Published" })]);
    const parties = [["Marketplace Account|" + account, "Business: " + ctx.account.account_name]].concat(
      team.agents.map((a) => ["Marketplace Agent|" + a.name, "Agent: " + a.full_name]), listings.map((l) => ["Marketplace Property Listing|" + l.name, "Listing: " + l.title]));
    root.innerHTML = head(T.verification, "A verified badge appears only after our team approves your documents. Documents are stored privately.") +
      table([{ label: "Request", key: "name" }, { label: "For", render: (r) => esc(r.party_type.replace("Marketplace ", "") + " " + r.party) }, { label: "Submitted", render: (r) => esc(date(r.submitted_on)) },
        { label: "Status", render: (r) => badge(r.status) }, { label: "Notes", key: "reviewer_notes" }], reqs, "No verification requests yet.") +
      `<form class="mp-panel mp-formgrid" style="margin-top:16px" data-vf><b class="wide">New request</b>
        ${field("party", "Verify", select("party", parties, parties[0][0]), true)}
        ${field("document_type", "Document type", select("document_type", ["Trade Licence", "Brokerage Licence", "ID Document", "Title Deed", "Advertising Permit", "Authorization Letter", "Proof of Address", "Other"], "Trade Licence"))}
        <div class="mp-field"><label>File</label><input type="file" accept=".pdf,image/*" data-vfile></div>
        <ul class="wide" data-vlist></ul>
        ${field("notes", "Notes", '<textarea class="mp-textarea" name="notes"></textarea>', true)}
        <div class="wide"><button class="mp-btn mp-btn-primary">Submit for verification</button></div></form>`;
    const docs = [];
    $("[data-vfile]", root).addEventListener("change", async (e) => {
      const r = await act(() => upload("portal.upload_verification_document", {}, e.target.files[0]), "Uploaded");
      docs.push({ document_type: $("[name=document_type]", root).value, attachment: r.url });
      $("[data-vlist]", root).innerHTML = docs.map((d) => `<li>${esc(d.document_type)} ✓</li>`).join(""); e.target.value = "";
    });
    $("[data-vf]", root).addEventListener("submit", async (e) => {
      e.preventDefault(); const [pt, p] = $("[name=party]", root).value.split("|");
      await act(() => api("portal.submit_verification", { party_type: pt, party: p, documents: docs, notes: $("[name=notes]", root).value }), "Submitted");
      render("verification");
    });
  };

  // ------------------------------------------------------------------ ERP integrations
  SECTIONS.integrations = async () => {
    const d = await get("portal.integrations_overview");
    const e = d.entitlements;
    if (!e.erp_integration) {
      root.innerHTML = head(T.integrations) + `<div class="mp-cta gold"><div><h2>Publish from thinkNXG Estate ERP</h2><p>Your plan does not include ERP publishing. Choose an ERP Connect, Agency or Enterprise plan to connect your ERP.</p></div>
        <div class="mp-row" style="justify-content:flex-end"><a class="mp-btn mp-btn-gold" href="/portal/billing" data-go="billing">See plans</a></div></div>`;
      return;
    }
    root.innerHTML = head(T.integrations, `${d.installations.filter((i) => ["Active", "Pending"].includes(i.status)).length} of ${e.max_erp_installations} installations · ${e.api_requests_per_day || "—"} API requests a day · bulk publishing ${e.bulk_publish ? "included" : "not included"}`) +
      table([{ label: "Installation", render: (r) => `<b>${esc(r.installation_label)}</b><div class="mp-muted">${esc(r.site_url)}</div><div class="mp-muted">Key ${esc(r.api_key || "")} · ${esc(r.connector_version || "connector not seen yet")}</div>` },
        { label: "Status", render: (r) => badge(r.status) + " " + badge(r.health) }, { label: "Last seen", render: (r) => esc(dt(r.last_seen_on)) },
        { label: "Published", render: (r) => `${r.published} / ${r.listings}`, num: true }, { label: "Requests today", key: "requests_today", num: true },
        { label: "Leads waiting", key: "pending_leads", num: true }, { label: "Failed deliveries", key: "failed_deliveries", num: true },
        { label: "", render: (r) => r.status === "Revoked" ? "" : `<div class="mp-row" style="gap:4px"><button class="mp-btn mp-btn-ghost mp-btn-sm" data-rotate="${esc(r.name)}">New keys</button>${r.failed_deliveries ? `<button class="mp-btn mp-btn-ghost mp-btn-sm" data-retry="${esc(r.name)}">Retry leads</button>` : ""}<button class="mp-btn mp-btn-ghost mp-btn-sm" data-revoke="${esc(r.name)}">Revoke</button></div>` }],
      d.installations, "No ERP installation connected yet.") +
      `<form class="mp-panel mp-formgrid" style="margin-top:16px" data-inst><b class="wide">Connect an ERP installation</b>
        ${field("label", "Name", input("label", "", 'required placeholder="Head office ERP"'))}${field("site_url", "ERP site address", input("site_url", "", 'required placeholder="https://erp.example.com"'))}
        ${field("lead_delivery", "Lead delivery", select("lead_delivery", [["Push and Pull", "Push to ERP, pull as fallback"], ["Push", "Push only"], ["Pull", "Pull only"]], "Push and Pull"))}
        <div class="wide"><button class="mp-btn mp-btn-primary">Create installation and keys</button></div></form>
      <h2 style="font-size:17px;margin:24px 0 10px">Synchronisation log</h2>` +
      table([{ label: "Time", render: (r) => esc(dt(r.creation)) }, { label: "Operation", key: "operation" }, { label: "Status", render: (r) => badge(r.status) },
        { label: "HTTP", key: "http_status", num: true }, { label: "Source", render: (r) => esc([r.source_doctype, r.source_name].filter(Boolean).join(" ")) },
        { label: "Listing", key: "listing" }, { label: "Message", render: (r) => `<span class="mp-muted">${esc(r.message || "")}</span>` }, { label: "ms", key: "duration_ms", num: true }], d.logs, "No API calls yet.") +
      `<h2 style="font-size:17px;margin:24px 0 10px">API usage</h2>` + table([{ label: "Date", key: "usage_date" }, { label: "Installation", key: "installation" }, { label: "Requests", key: "requests", num: true }, { label: "Rejected", key: "rejected", num: true }], d.usage, "No usage yet.");
    $("[data-inst]", root).addEventListener("submit", async (ev) => { ev.preventDefault(); const r = await act(() => api("portal.create_installation", formData(ev.target))); showKeys(r); });
    $$("[data-rotate]", root).forEach((b) => b.addEventListener("click", async () => { if (confirm("Generate new keys? The old keys stop working immediately.")) showKeys(await act(() => api("portal.rotate_installation", { installation: b.dataset.rotate }))); }));
    $$("[data-revoke]", root).forEach((b) => b.addEventListener("click", async () => { if (confirm("Revoke this installation? Its listings stay but it can no longer publish.")) { await act(() => api("portal.revoke_installation", { installation: b.dataset.revoke }), "Revoked"); render("integrations"); } }));
    $$("[data-retry]", root).forEach((b) => b.addEventListener("click", async () => { await act(() => api("portal.retry_deliveries", { installation: b.dataset.retry }), "Retried"); render("integrations"); }));
  };
  function showKeys(k) {
    const row = (l, v) => `<div style="margin-bottom:10px"><b>${esc(l)}</b><div class="mp-secret">${esc(v)}</div></div>`;
    const m = modal(`<div class="mp-modal-head"><h3>Connection details</h3><button class="mp-iconbtn" data-close>×</button></div>
      <div class="mp-alert warn" style="margin-bottom:12px">Copy these now. The secrets are shown only once.</div>
      ${row("Marketplace address", k.hub_url)}${row("API key", k.api_key)}${row("API secret", k.api_secret)}${row("Webhook secret", k.webhook_secret)}${row("Installation ID", k.installation_id)}
      <p class="mp-muted">On your thinkNXG Estate site open <b>Marketplace Connector Settings</b>, paste the values and press <b>Test connection</b>.</p>
      <button class="mp-btn mp-btn-primary" data-copy>Copy all</button>`);
    $("[data-copy]", m).addEventListener("click", async () => { await navigator.clipboard.writeText(JSON.stringify(k, null, 2)); toast(window.MP.T.copied); });
    m.addEventListener("click", (e) => { if (e.target.closest("[data-close]")) render("integrations"); });
  }

  // ------------------------------------------------------------------ My Public Portal
  const PP_TABS = [["overview", "Overview"], ["branding", "Branding"], ["appearance", "Appearance"], ["pages", "Content pages"],
    ["listings", "Listings"], ["domains", "Domains"], ["seo", "SEO and marketing"], ["analytics", "Analytics"]];
  const plain = (html) => String(html || "").replace(/<br\s*\/?>/gi, "\n").replace(/<\/p>\s*<p>/gi, "\n\n").replace(/<[^>]+>/g, "");
  const toHtml = (text) => String(text || "").split(/\n{2,}/).map((p) => p.trim()).filter(Boolean).map((p) => `<p>${esc(p).replace(/\n/g, "<br>")}</p>`).join("");
  const siteLink = (u) => (u ? `<a href="${esc(u)}" target="_blank" rel="noopener">${esc(u)}</a>` : "—");

  SECTIONS.publicportal = async (tab) => {
    tab = PP_TABS.some((t) => t[0] === tab) ? tab : "overview";
    const d = await get("public_portal.overview", { website: window.__ppSite || "" });
    if (!d.eligible) {
      root.innerHTML = head("My Public Portal") + `<div class="mp-cta gold"><div><h2>Your own website, included with your listings</h2><p>Your current plan does not include a public website. Choose a plan with My Public Portal to get a branded website with your listings, enquiry forms and your own domain.</p></div>
        <div class="mp-row" style="justify-content:flex-end"><a class="mp-btn mp-btn-gold" href="/portal/billing" data-go="billing">See plans</a></div></div>`;
      return;
    }
    if (!d.site) {
      root.innerHTML = head("My Public Portal", "A dedicated website for your listings") + `<div class="mp-panel"><h3 style="margin:0 0 8px">Create your website</h3>
        <p class="mp-muted">Your published listings appear on your website automatically. You can brand it, add pages and connect your own domain.</p>
        ${d.can_create || ctx.agent ? `<button class="mp-btn mp-btn-primary" data-create>Create my website</button>` : `<p class="mp-muted">Ask an account admin to create the website.</p>`}</div>`;
      const b = $("[data-create]", root);
      if (b) b.addEventListener("click", async () => { const r = await act(() => api("public_portal.create", {}), "Website created"); window.__ppSite = r.name; render("publicportal/branding"); });
      return;
    }
    const site = d.site, f = site.features, custom = !!f.customization;
    window.__ppSite = site.name;
    const nav = `<div class="mp-subtabs">${PP_TABS.map(([k, l]) => `<a href="/portal/publicportal/${k}" data-go="publicportal/${k}" class="${k === tab ? "is-on" : ""}">${esc(l)}</a>`).join("")}</div>`;
    const url = site.urls.primary || site.urls.preview;
    const actions = `${isAdmin() ? `<button class="mp-btn ${site.status === "Active" ? "mp-btn-ghost" : "mp-btn-primary"}" data-toggle>${site.status === "Active" ? "Take offline" : "Publish website"}</button>` : ""}`;
    const header = head(site.website_name || "My Public Portal", `${badge(site.status)} ${url ? siteLink(url) : ""}`, actions);
    const gate = (what) => custom ? "" : `<div class="mp-alert warn" style="margin-bottom:12px">${esc(what)} are not included in your plan. <a href="/portal/billing" data-go="billing">See plans</a></div>`;
    const dis = custom ? "" : "disabled";
    const reload = () => render("publicportal/" + tab);
    const save = async (form, extra) => { await act(() => api("public_portal.save_settings", { website: site.name, values: Object.assign(formData(form), extra || {}) }), "Saved"); reload(); };
    const imageField = (name, label, value, needsCustom) => `<div class="mp-field"><label>${esc(label)}</label>${value ? `<img src="${esc(value)}" alt="" style="max-height:56px;border-radius:8px;margin-bottom:6px">` : ""}
      <input type="file" accept="image/*" data-img="${name}" ${needsCustom && !custom ? "disabled" : ""}></div>`;
    const bindImages = () => $$("[data-img]", root).forEach((i) => i.addEventListener("change", async () => {
      if (!i.files[0]) return; await act(() => upload("public_portal.upload_image", { website: site.name, field: i.dataset.img }, i.files[0]), "Uploaded"); reload(); }));
    let body = "";

    if (tab === "overview") {
      const live = site.live_listings;
      body = `<div class="mp-kpis">${kpi("Status", site.status)}${kpi("Listings shown", live == null ? "—" : live)}${kpi("Visits", site.total_visits || 0)}${kpi("Enquiries", site.total_enquiries || 0)}${kpi("Plan", f.plan || "—")}</div>
        <div class="mp-panel" style="margin-top:14px"><b>Your addresses</b><p>${site.urls.primary ? siteLink(site.urls.primary) : "Connect a domain to use your own address."}</p>
        ${site.urls.preview ? `<p class="mp-muted">Preview link: ${siteLink(site.urls.preview)} (not indexed by search engines)</p>` : ""}</div>
        <div class="mp-panel" style="margin-top:14px"><b>What your plan includes</b><ul class="mp-muted"><li>Branding and appearance: ${custom ? "included" : "not included"}</li>
        <li>Premium themes: ${f.premium_themes ? "included" : "not included"}</li><li>Custom domains: ${f.max_domains || 0}</li><li>Website analytics: ${f.analytics ? "included" : "not included"}</li></ul></div>
        <p class="mp-muted" style="margin-top:12px">Your published marketplace listings appear on your website automatically. Use the Listings tab to hide, feature or reorder them.</p>`;
    } else if (tab === "branding") {
      body = `<form class="mp-panel" data-form><div class="mp-formgrid">
        ${field("website_name", "Website name", input("website_name", site.website_name, "required"))}${field("tagline", "Tagline", input("tagline", site.tagline))}
        ${field("subdomain", "Web address", input("subdomain", site.subdomain, `required pattern="[a-z0-9\\-]+"`) + `<small class="mp-muted">.${esc(d.root_domain || "")}</small>`)}
        ${imageField("logo", "Logo", site.logo, false)}
        ${field("contact_email", "Contact email", input("contact_email", site.contact_email, 'type="email"'))}${field("contact_phone", "Phone", input("contact_phone", site.contact_phone))}
        ${field("contact_whatsapp", "WhatsApp number", input("contact_whatsapp", site.contact_whatsapp, 'placeholder="+968…"'))}${field("contact_address", "Address", input("contact_address", site.contact_address))}
        ${field("about", "About", `<textarea class="mp-textarea" name="about" rows="6">${esc(plain(site.about))}</textarea>`, true)}
        <b class="wide">Social links</b>
        ${["facebook_url", "instagram_url", "x_url", "linkedin_url", "youtube_url"].map((k) => field(k, k.replace("_url", "").replace(/^./, (c) => c.toUpperCase()), input(k, site[k], 'type="url" placeholder="https://"'))).join("")}
        <div class="wide"><button class="mp-btn mp-btn-primary">Save</button></div></div></form>`;
    } else if (tab === "appearance") {
      const themes = d.themes || [];
      body = gate("Custom branding and appearance controls") + `<div class="mp-panel" style="margin-bottom:14px"><b>Theme</b><div class="mp-grid" style="margin-top:10px">${themes.map((t) => `
        <label class="mp-panel" style="cursor:pointer;border:2px solid ${t.name === site.theme ? "var(--mp-teal)" : "transparent"}">
        <input type="radio" name="theme" value="${esc(t.name)}" ${t.name === site.theme ? "checked" : ""} ${t.locked ? "disabled" : ""}>
        <span style="display:inline-block;width:14px;height:14px;border-radius:50%;background:${esc(t.default_primary)};vertical-align:middle"></span> <b>${esc(t.theme_name)}</b> ${t.is_premium ? badge("Premium") : ""}
        <div class="mp-muted">${esc(t.description || "")}</div>${t.locked ? `<div class="mp-muted">Not included in your plan</div>` : ""}</label>`).join("")}</div></div>
        <form class="mp-panel" data-form><div class="mp-formgrid">
        ${field("primary_color", "Primary colour", input("primary_color", site.primary_color || "#0F766E", `type="color" ${dis}`))}${field("secondary_color", "Secondary colour", input("secondary_color", site.secondary_color || "#0F172A", `type="color" ${dis}`))}
        ${field("font_family", "Font", select("font_family", ["Modern Sans", "Classic Serif", "Humanist Sans"], site.font_family || "Modern Sans", dis))}
        ${field("hero_heading", "Headline", input("hero_heading", site.hero_heading, dis), false)}${field("hero_subheading", "Sub-headline", input("hero_subheading", site.hero_subheading, dis))}
        ${imageField("banner_image", "Banner image", site.banner_image, true)}${imageField("favicon", "Favicon", site.favicon, true)}
        ${field("listing_layout", "Listing layout", select("listing_layout", ["Grid", "List"], site.listing_layout || "Grid", dis))}${field("listings_per_page", "Listings per page", input("listings_per_page", site.listings_per_page || 12, `type="number" min="3" max="48" ${dis}`))}
        ${field("default_sort", "Default order", select("default_sort", ["Curated", "Newest", "Price: Low to High", "Price: High to Low"], site.default_sort || "Curated", dis))}
        ${field("featured_limit", "Featured on home page", input("featured_limit", site.featured_limit || 6, `type="number" min="0" max="24" ${dis}`))}
        <div class="mp-checks wide"><label><input type="checkbox" name="show_search" ${site.show_search ? "checked" : ""} ${dis}> Search bar</label><label><input type="checkbox" name="show_featured" ${site.show_featured ? "checked" : ""} ${dis}> Featured properties</label>
        ${d.website_type !== "Agent" ? `<label><input type="checkbox" name="show_projects" ${site.show_projects ? "checked" : ""} ${dis}> Projects</label><label><input type="checkbox" name="show_agents" ${site.show_agents ? "checked" : ""} ${dis}> Team</label>` : ""}</div>
        <div class="wide"><button class="mp-btn mp-btn-primary" ${dis}>Save appearance</button></div></div></form>`;
    } else if (tab === "pages") {
      const rows = await get("public_portal.pages", { website: site.name });
      body = gate("Content pages") + head2("Pages on your website", `<button class="mp-btn mp-btn-primary" data-newpage ${dis}>+ New page</button>`) +
        table([{ label: "Title", render: (r) => `<b>${esc(r.title)}</b><div class="mp-muted">/${esc(r.slug)}</div>` }, { label: "Type", key: "page_type" },
          { label: "Status", render: (r) => badge(r.is_published ? "Published" : "Draft") }, { label: "Menu", render: (r) => (r.show_in_menu ? "Yes" : "No") },
          { label: "", render: (r) => `<div class="mp-row" style="gap:4px"><button class="mp-btn mp-btn-ghost mp-btn-sm" data-editpage="${esc(r.name)}">Edit</button><button class="mp-btn mp-btn-ghost mp-btn-sm" data-delpage="${esc(r.name)}">Delete</button></div>` }], rows, "No extra pages yet. About and Contact are always available.");
      root.__pages = rows;
    } else if (tab === "listings") {
      const r = await get("public_portal.site_listings", { website: site.name });
      body = `<p class="mp-muted">Your published listings appear here automatically. Hiding, featuring or reordering only changes your website; it never changes your listing in the marketplace.</p>` +
        table([{ label: "Listing", render: (x) => `<b>${esc(x.title)}</b><div class="mp-muted">${esc(x.location_label || "")}</div>` }, { label: "Status", render: (x) => badge(x.status) },
          { label: "On website", render: (x) => `<input type="checkbox" data-on="${esc(x.name)}" ${x.enabled ? "checked" : ""}>` },
          { label: "Featured", render: (x) => `<input type="checkbox" data-feat="${esc(x.name)}" ${x.featured ? "checked" : ""}>` },
          { label: "Order", render: (x) => `<input class="mp-input" style="width:70px" type="number" min="0" data-ord="${esc(x.name)}" value="${x.sort_order}">` }], r.rows, "No listings yet. Publish a listing and it appears here.");
    } else if (tab === "domains") {
      const dm = await get("public_portal.domains", { website: site.name });
      body = `<div class="mp-alert info" style="margin-bottom:12px">Your free address is always available. ${dm.custom_domains ? `Your plan includes ${dm.max_domains} custom domain${dm.max_domains > 1 ? "s" : ""}.` : "Custom domains are not included in your plan."}</div>` +
        table([{ label: "Domain", render: (x) => `<b>${esc(x.domain)}</b> ${x.is_primary ? badge("Primary") : ""}<div class="mp-muted">${esc(x.kind)}${x.last_error ? " · " + esc(x.last_error) : ""}</div>` }, { label: "Status", render: (x) => badge(x.status) },
          { label: "SSL", render: (x) => badge(x.ssl_status || "—") + (x.ssl_expires_on ? `<div class="mp-muted">until ${esc(date(x.ssl_expires_on))}</div>` : "") },
          { label: "", render: (x) => x.kind === "Subdomain" ? "" : `<div class="mp-row" style="gap:4px">${x.status !== "Active" ? `<button class="mp-btn mp-btn-primary mp-btn-sm" data-verify="${esc(x.domain)}">Verify</button><button class="mp-btn mp-btn-ghost mp-btn-sm" data-how="${esc(x.domain)}">DNS setup</button>` : `<button class="mp-btn mp-btn-ghost mp-btn-sm" data-ssl="${esc(x.domain)}">Check SSL</button>${x.is_primary ? "" : `<button class="mp-btn mp-btn-ghost mp-btn-sm" data-primary="${esc(x.domain)}">Make primary</button>`}`}<button class="mp-btn mp-btn-ghost mp-btn-sm" data-rmdom="${esc(x.domain)}">Remove</button></div>` }], dm.rows, "No domains yet.") +
        (dm.custom_domains ? `<form class="mp-panel mp-formgrid" style="margin-top:14px" data-adddom><b class="wide">Connect your own domain</b>${field("domain", "Domain name", input("domain", "", 'required placeholder="www.yourcompany.com"'), true)}
          <div class="wide"><button class="mp-btn mp-btn-primary">Add domain</button></div></form>` : `<div class="mp-cta gold" style="margin-top:14px"><div><h2>Use your own domain</h2><p>Upgrade your plan to connect a domain such as www.yourcompany.com.</p></div><div class="mp-row" style="justify-content:flex-end"><a class="mp-btn mp-btn-gold" href="/portal/billing" data-go="billing">See plans</a></div></div>`);
    } else if (tab === "seo") {
      const base = site.urls.primary || site.urls.preview || "";
      body = gate("Advanced SEO settings") + `<form class="mp-panel" data-form><div class="mp-formgrid">
        ${field("seo_title", "Page title", input("seo_title", site.seo_title, 'maxlength="70"'))}${field("seo_keywords", "Keywords", input("seo_keywords", site.seo_keywords, dis))}
        ${field("seo_description", "Description", `<textarea class="mp-textarea" name="seo_description" rows="3" maxlength="160">${esc(site.seo_description || "")}</textarea>`, true)}
        ${imageField("og_image", "Social sharing image", site.og_image, true)}
        ${field("robots_txt", "Custom robots.txt (optional)", `<textarea class="mp-textarea" name="robots_txt" rows="4" ${dis}>${esc(site.robots_txt || "")}</textarea>`, true)}
        <div class="mp-checks wide"><label><input type="checkbox" name="noindex" ${site.noindex ? "checked" : ""}> Ask search engines not to index my website</label></div>
        <div class="wide"><button class="mp-btn mp-btn-primary">Save</button></div></div></form>
        <div class="mp-panel" style="margin-top:14px"><b>Built for search</b><p class="mp-muted">Canonical addresses, Open Graph tags, structured data, a sitemap and robots.txt are generated for you.</p>
        <p>${site.urls.primary ? `${siteLink(base + "/sitemap.xml")}<br>${siteLink(base + "/robots.txt")}` : "Connect and verify a domain to publish a sitemap on your own address."}</p></div>`;
    } else if (tab === "analytics") {
      if (!f.analytics) body = `<div class="mp-cta gold"><div><h2>Website analytics</h2><p>Visits, property views, searches and enquiries by source are included with higher plans.</p></div><div class="mp-row" style="justify-content:flex-end"><a class="mp-btn mp-btn-gold" href="/portal/billing" data-go="billing">See plans</a></div></div>`;
      else {
        const a = await get("public_portal.analytics", { website: site.name, days: 30 });
        const t = a.totals;
        body = `<div class="mp-kpis">${kpi("Visits", t.visits)}${kpi("Property views", t.property_views)}${kpi("Searches", t.searches)}${kpi("Enquiries", t.enquiries)}${kpi("Contact clicks", t.contact_clicks)}</div>
          <h2 style="font-size:17px;margin:20px 0 10px">Enquiries by source</h2>` + table([{ label: "Source", key: "k" }, { label: "Enquiries", key: "v", num: true }], Object.entries(a.enquiries_by_source).map(([k, v]) => ({ k, v })), "No enquiries yet.") +
          `<h2 style="font-size:17px;margin:20px 0 10px">Last 30 days</h2>` + table([{ label: "Date", key: "stat_date" }, { label: "Visits", key: "visits", num: true }, { label: "Property views", key: "property_views", num: true },
            { label: "Searches", key: "searches", num: true }, { label: "Enquiries", key: "enquiries", num: true }], a.series.slice().reverse(), "No traffic recorded yet.");
      }
    }
    root.innerHTML = header + nav + `<div style="margin-top:14px">${body}</div>`;

    // wiring
    const tg = $("[data-toggle]", root);
    if (tg) tg.addEventListener("click", async () => { await act(() => api("public_portal.set_status", { website: site.name, active: site.status === "Active" ? 0 : 1 }), site.status === "Active" ? "Website is offline" : "Website is live"); reload(); });
    bindImages();
    const form = $("[data-form]", root);
    if (form) form.addEventListener("submit", async (ev) => {
      ev.preventDefault(); const extra = {};
      if (tab === "branding") extra.about = toHtml(form.elements.about.value);
      if (tab === "appearance") { const t = $("input[name=theme]:checked", root); if (t) extra.theme = t.value; }
      await save(form, extra);
    });
    if (tab === "appearance") $$("input[name=theme]", root).forEach((r) => r.addEventListener("change", async () => { await act(() => api("public_portal.save_settings", { website: site.name, values: { theme: r.value } }), "Theme applied"); reload(); }));
    if (tab === "pages") {
      const editor = (row) => {
        const m = modal(`<div class="mp-modal-head"><h3>${row ? "Edit page" : "New page"}</h3><button class="mp-iconbtn" data-close>×</button></div><form class="mp-formgrid" data-pageform>
          ${field("title", "Title", input("title", row ? row.title : "", "required"))}${field("slug", "Address", input("slug", row ? row.slug : "", 'placeholder="auto"'))}
          ${field("page_type", "Type", select("page_type", ["About", "Contact", "Services", "Team", "Privacy Policy", "Terms and Conditions", "Custom"], row ? row.page_type : "Custom"))}${field("sort_order", "Order", input("sort_order", row ? row.sort_order : 0, 'type="number"'))}
          ${field("content", "Content", `<textarea class="mp-textarea" name="content" rows="10">${esc(plain(row ? row.content : ""))}</textarea>`, true)}
          ${field("meta_description", "Search description", input("meta_description", row ? row.meta_description : ""), true)}
          <div class="mp-checks wide"><label><input type="checkbox" name="is_published" ${!row || row.is_published ? "checked" : ""}> Published</label><label><input type="checkbox" name="show_in_menu" ${!row || row.show_in_menu ? "checked" : ""}> Show in menu</label></div>
          <div class="wide"><button class="mp-btn mp-btn-primary">Save page</button></div></form>`);
        $("[data-pageform]", m).addEventListener("submit", async (ev) => { ev.preventDefault(); const v = formData(ev.target); v.content = toHtml(v.content);
          await act(() => api("public_portal.save_page", Object.assign({ website: site.name, values: v }, row ? { name: row.name } : {})), "Saved"); m.remove(); reload(); });
      };
      const np = $("[data-newpage]", root); if (np) np.addEventListener("click", () => editor(null));
      $$("[data-editpage]", root).forEach((b) => b.addEventListener("click", () => editor((root.__pages || []).find((x) => x.name === b.dataset.editpage))));
      $$("[data-delpage]", root).forEach((b) => b.addEventListener("click", async () => { if (confirm("Delete this page?")) { await act(() => api("public_portal.delete_page", { website: site.name, name: b.dataset.delpage }), "Deleted"); reload(); } }));
    }
    if (tab === "listings") {
      const upd = async (name) => { await act(() => api("public_portal.save_listing_setting", { website: site.name, listing: name, enabled: $(`[data-on="${name}"]`, root).checked ? 1 : 0,
        featured: $(`[data-feat="${name}"]`, root).checked ? 1 : 0, sort_order: $(`[data-ord="${name}"]`, root).value || 0 }), "Saved"); };
      $$("[data-on],[data-feat],[data-ord]", root).forEach((el) => el.addEventListener("change", () => upd(el.dataset.on || el.dataset.feat || el.dataset.ord)));
    }
    if (tab === "domains") {
      const show = (ins, domain) => {
        const m = modal(`<div class="mp-modal-head"><h3>Connect ${esc(domain)}</h3><button class="mp-iconbtn" data-close>×</button></div>
          <p>Add one of these DNS records at your domain provider, then press Verify.</p>
          ${table([{ label: "Type", key: "type" }, { label: "Name", key: "host" }, { label: "Value", render: (r) => `<code>${esc(r.value)}</code>` }], ins.records, "Ask your administrator for the platform DNS target.")}
          <p class="mp-muted" style="margin-top:10px">Alternatively, prove ownership with a TXT record <code>${esc(ins.txt.host)}</code> = <code>${esc(ins.txt.value)}</code>. The platform also checks <code>${esc(ins.challenge.url)}</code>.</p>
          <p class="mp-muted">${esc(ins.note)} A free SSL certificate is arranged automatically once the domain is verified.</p>`);
        return m;
      };
      const ad = $("[data-adddom]", root);
      if (ad) ad.addEventListener("submit", async (ev) => { ev.preventDefault(); const r = await act(() => api("public_portal.add_domain", { website: site.name, domain: ev.target.elements.domain.value })); show(r.instructions, r.domain).addEventListener("click", (e) => { if (e.target.closest("[data-close]")) reload(); }); });
      $$("[data-how]", root).forEach((b) => b.addEventListener("click", async () => show(await get("public_portal.domain_instructions", { website: site.name, domain: b.dataset.how }), b.dataset.how)));
      $$("[data-verify]", root).forEach((b) => b.addEventListener("click", async () => { const r = await act(() => api("public_portal.verify_domain", { website: site.name, domain: b.dataset.verify })); toast(r.status === "Active" ? "Domain verified" : (r.last_error || "Not verified yet")); reload(); }));
      $$("[data-ssl]", root).forEach((b) => b.addEventListener("click", async () => { const r = await act(() => api("public_portal.check_ssl", { website: site.name, domain: b.dataset.ssl })); toast("SSL: " + r.ssl_status); reload(); }));
      $$("[data-primary]", root).forEach((b) => b.addEventListener("click", async () => { await act(() => api("public_portal.make_primary", { website: site.name, domain: b.dataset.primary }), "Primary domain set"); reload(); }));
      $$("[data-rmdom]", root).forEach((b) => b.addEventListener("click", async () => { if (confirm("Remove this domain from your website?")) { await act(() => api("public_portal.remove_domain", { website: site.name, domain: b.dataset.rmdom }), "Removed"); reload(); } }));
    }
  };
  function head2(title, actions) { return `<div class="mp-row" style="justify-content:space-between;align-items:center;margin-bottom:10px"><h2 style="font-size:17px;margin:0">${esc(title)}</h2><div>${actions || ""}</div></div>`; }

  // ------------------------------------------------------------------ profile
  SECTIONS.profile = async () => {
    const p = await get("portal.profile");
    const admin = isAdmin();
    root.innerHTML = head(T.profile, `${esc(p.account_type)} · ${badge(p.verification_status)}`) + `<form class="mp-panel" data-prof><div class="mp-formgrid">
      ${field("account_name", "Display name", input("account_name", p.account_name, "required"))}${field("email", "Email", input("email", p.email, 'type="email"'))}
      ${field("phone", "Phone", input("phone", p.phone))}${field("whatsapp", "WhatsApp", input("whatsapp", p.whatsapp))}${field("website", "Website", input("website", p.website))}
      ${field("registration_number", "Commercial registration", input("registration_number", p.registration_number))}${field("license_number", "Brokerage licence", input("license_number", p.license_number))}
      ${field("tax_id", "Tax ID", input("tax_id", p.tax_id))}${field("established_year", "Established", input("established_year", p.established_year, 'type="number"'))}
      ${field("address", "Address", input("address", p.address), true)}
      ${field("about", "About", `<textarea class="mp-textarea" name="about" rows="5">${esc((p.about || "").replace(/<[^>]+>/g, ""))}</textarea>`, true)}
      <label class="mp-checks"><label><input type="checkbox" name="public_profile" ${p.public_profile ? "checked" : ""}> Show a public profile page</label></label>
      <b class="wide" style="margin-top:8px">Billing details</b>
      ${field("billing_name", "Billing name", input("billing_name", p.billing_name))}${field("billing_email", "Billing email", input("billing_email", p.billing_email))}
      ${field("billing_tax_id", "Billing tax ID", input("billing_tax_id", p.billing_tax_id))}${field("billing_address", "Billing address", input("billing_address", p.billing_address), true)}
      </div>${admin ? '<button class="mp-btn mp-btn-primary" style="margin-top:14px">Save</button>' : ""}</form>
      <div class="mp-panel" style="margin-top:16px"><b>Logo</b><div class="mp-row" style="margin-top:8px">${p.logo ? `<img src="${esc(p.logo)}" alt="" style="width:64px;height:64px;border-radius:12px;object-fit:cover">` : ""}${admin ? '<input type="file" accept="image/*" data-logo>' : ""}</div></div>
      ${p.slug && p.public_profile && p.account_type !== "ERP Customer" ? `<p style="margin-top:12px"><a class="mp-link" target="_blank" href="/${p.account_type === "Developer" ? "developer" : "agency"}/${esc(p.slug)}">View public profile</a></p>` : ""}`;
    $("[data-prof]", root).addEventListener("submit", async (e) => { e.preventDefault(); await act(() => api("portal.update_profile", { data: formData(e.target) }), "Saved"); });
    const logo = $("[data-logo]", root); if (logo) logo.addEventListener("change", async () => { await act(() => upload("portal.upload_logo", { field: "logo" }, logo.files[0]), "Logo updated"); render("profile"); });
  };

  async function boot() {
    await loadContext();
    render(P.section);
  }
  boot();
})();
