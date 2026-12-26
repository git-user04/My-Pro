import { api } from "./api.js";
import { el, money, statusBadge, when } from "./dom.js";
import { initLayout, showMessage } from "./layout.js";

const $ = (id) => document.getElementById(id);
const id = Number(new URLSearchParams(location.search).get("id"));
let user, r;
const msg = (kind, text) => showMessage($("msg"), kind, text);

async function act(path, body, ok, confirmText) {
  if (confirmText && !confirm(confirmText)) return;
  try { await api(path, { method: "POST", body: body || {} }); await load(); msg("ok", ok); }
  catch (err) { msg("error", err.message); }
}

function shareSelect() {
  return el("select", { id: "share", "aria-label": "Contact detail to share" },
    el("option", { value: "email" }, "My email address"),
    el("option", { value: "phone", disabled: !user.contact_phone }, user.contact_phone ? "My phone number" : "My phone number (add one in Settings)"));
}

function meetupForm() {
  const place = el("input", { id: "place", type: "text", maxlength: "200", placeholder: "e.g. Main library entrance" });
  const at = el("input", { id: "at", type: "datetime-local", min: new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16) });
  return el("form", { class: "stackbox", onsubmit: (e) => {
    e.preventDefault();
    if (!at.value) return msg("error", "Choose a date and time.");
    act(`/api/requests/${id}/meetup`, { place: place.value, scheduled_at: new Date(at.value).toISOString() },
      r.meetup ? "Your new proposal was sent." : "Meetup proposed. The other person needs to confirm.");
  } },
    el("h3", {}, r.meetup ? "Suggest a different time or place" : "Propose a meetup"),
    el("div", { class: "field" }, el("label", { for: "place" }, "Where?"), place),
    el("div", { class: "field" }, el("label", { for: "at" }, "When?"), at),
    el("button", { class: "btn accent", type: "submit" }, "Send proposal"));
}

function safety() {
  return el("div", { class: "alert info" }, el("strong", {}, "Stay safe"), el("ul", { class: "tips" }, ...r.safety_tips.map((t) => el("li", {}, t))));
}

function rateForm() {
  const score = el("select", { id: "score", "aria-label": "Rating" }, ...[5, 4, 3, 2, 1].map((n) => el("option", { value: n }, `${"★".repeat(n)}${"☆".repeat(5 - n)} (${n})`)));
  const comment = el("input", { id: "comment", type: "text", maxlength: "300", placeholder: "Optional comment" });
  return el("form", { class: "stackbox", onsubmit: (e) => { e.preventDefault();
    act(`/api/requests/${id}/rate`, { score: Number(score.value), comment: comment.value || undefined }, "Thanks for your rating."); } },
    el("h3", {}, `Rate ${r.other_party.first_name}`), score, comment, el("button", { class: "btn accent", type: "submit" }, "Submit rating"));
}

function render() {
  $("title").textContent = r.listing.title;
  $("sub").replaceChildren(
    `${r.role === "buyer" ? "Seller" : "Buyer"}: ${r.other_party?.first_name || ""}`,
    r.other_party?.rating_count ? ` · ★ ${r.other_party.rating_avg.toFixed(1)} (${r.other_party.rating_count})` : "", " · ",
    el("a", { href: `/listing.html?id=${r.listing.id}` }, "View listing"));
  $("status").replaceChildren(statusBadge(r.status), el("span", { class: "muted" }, ` ${money(r.listing.price, r.listing.currency)}` +
    (r.offered_price != null ? ` · offer ${money(r.offered_price, r.listing.currency)}` : "")));
  $("note").replaceChildren(...(r.message ? [el("strong", {}, r.role === "seller" ? "Their message: " : "Your message: "), r.message] : []));

  const contact = $("contact");
  contact.hidden = !r.contact;
  if (r.contact) contact.replaceChildren(el("strong", {}, `${r.contact.name}'s ${r.contact.method === "phone" ? "phone number" : "email"}: `), r.contact.value);

  const mu = $("meetup");
  mu.hidden = !r.meetup;
  if (r.meetup) {
    mu.replaceChildren(el("h2", { class: "h3" }, "Meetup"), el("p", {}, `${r.meetup.place}, ${when(r.meetup.scheduled_at)}`),
      el("span", { class: `badge ${r.meetup.status === "confirmed" ? "verified" : "pending"}` },
        r.meetup.status === "confirmed" ? "Confirmed" : r.meetup.proposed_by_me ? "Waiting for the other person" : "Needs your answer"));
  }

  const a = r.actions, box = [];
  if (a.includes("accept")) {
    const sel = shareSelect();
    box.push(el("div", { class: "stackbox" }, el("label", { for: "share" }, "If you accept, share my:"), sel,
      el("p", { class: "hint" }, "The buyer's chosen detail is revealed to you, and yours to them, only after you accept."),
      el("div", { class: "row" },
        el("button", { class: "btn accent", type: "button", onclick: () => act(`/api/requests/${id}/accept`, { share_contact: sel.value }, "Accepted. The listing is reserved.") }, "Accept"),
        el("button", { class: "btn secondary", type: "button", onclick: () => act(`/api/requests/${id}/decline`, {}, "Request declined.", "Decline this request?") }, "Decline"))));
  }
  if (a.includes("confirm_meetup")) box.push(el("button", { class: "btn accent", type: "button", onclick: () => act(`/api/meetups/${r.meetup.id}/confirm`, {}, "Meetup confirmed.") }, "Confirm this meetup"));
  if (a.includes("propose_meetup")) { box.push(safety(), meetupForm()); }
  if (a.includes("rate")) box.push(rateForm());
  const row = [];
  if (a.includes("complete")) row.push(el("button", { class: "btn", type: "button", onclick: () => act(`/api/requests/${id}/complete`, {}, "Marked as sold.", "Confirm that you handed over the book?") }, "We swapped. Mark as sold"));
  if (a.includes("reopen")) row.push(el("button", { class: "btn secondary", type: "button", onclick: () => act(`/api/requests/${id}/reopen`, {}, "Listing reopened.", "The meetup fell through? This frees your listing for other buyers.") }, "Meetup fell through"));
  if (a.includes("cancel")) row.push(el("button", { class: "btn secondary", type: "button", onclick: () => act(`/api/requests/${id}/cancel`, {}, "Request cancelled.", "Cancel this request?") }, r.status === "accepted" ? "Cancel the exchange" : "Cancel request"));
  if (row.length) box.push(el("div", { class: "row" }, row));
  if (r.status === "queued") box.unshift(el("p", { class: "alert info" }, "Another buyer was accepted first. If that falls through, the seller can accept you."));
  $("actions").replaceChildren(...box);
}

async function load() { r = (await api(`/api/requests/${id}`)).request; render(); }

(async () => {
  user = await initLayout({ requireLogin: true });
  if (!user) return;
  try { await load(); } catch { $("title").textContent = "Request not found"; }
})();
