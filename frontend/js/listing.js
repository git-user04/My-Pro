import { api } from "./api.js";
import { CONDITION_LABELS, el, money, termLabel } from "./dom.js";
import { initLayout, showMessage } from "./layout.js";

const $ = (id) => document.getElementById(id);
const id = Number(new URLSearchParams(location.search).get("id"));

function row(label, value) { return value ? el("div", { class: "kv" }, el("dt", {}, label), el("dd", {}, value)) : null; }

function gallery(photos, title) {
  const main = el("img", { class: "gallery-main", src: photos[0]?.url || "", alt: `Photo of ${title}` });
  const thumbs = photos.length > 1 ? photos.map((p, i) => el("button", { class: "thumb-btn", type: "button", "aria-label": `Show photo ${i + 1}`,
    onclick: () => { main.src = p.url; } }, el("img", { src: p.url, alt: "" }))) : [];
  return el("div", {}, photos.length ? main : el("div", { class: "thumb-empty big" }, "No photo"), el("div", { class: "thumbs" }, thumbs));
}

async function main() {
  const user = await initLayout();
  let l;
  try { l = (await api(`/api/listings/${id}`)).listing; }
  catch { $("title").textContent = "Listing not found"; return; }
  document.title = `${l.book.title} | TextSwap`;
  $("title").textContent = l.book.title;
  $("byline").textContent = l.book.author + (l.book.edition ? ` · ${l.book.edition} edition` : "");
  $("gallery").replaceChildren(gallery(l.photos, l.book.title));

  $("price").textContent = money(l.price, l.currency);
  const badges = $("badges");
  badges.append(el("span", { class: "badge" }, CONDITION_LABELS[l.condition]));
  if (l.status !== "active") badges.append(el("span", { class: `badge ${l.status === "reserved" ? "pending" : ""}` }, l.status[0].toUpperCase() + l.status.slice(1)));
  if (l.expired) badges.append(el("span", { class: "badge pending" }, "Expired"));

  $("facts").replaceChildren(
    row("ISBN", l.book.isbn13),
    row("Course", l.course ? `${l.course.code} · ${l.course.institution}` : null),
    row("Semester", termLabel(l.term_season, l.term_year)),
    row("Meetup area", l.meetup_area),
    row("Seller", `${l.seller.first_name}, ${l.seller.city}` + (l.seller.rating_count ? ` · ★ ${l.seller.rating_avg.toFixed(1)} (${l.seller.rating_count} ratings)` : " · No ratings yet")));
  if (l.description) { $("notes").textContent = l.description; $("notes-box").hidden = false; }

  const side = $("side");
  if (l.limited) {
    side.replaceChildren(el("p", { class: "alert info" }, el("a", { href: `/login.html` }, "Log in"), " to see the full description, all photos and the meetup area."));
  } else if (l.is_owner) {
    side.replaceChildren(
      el("p", { class: "muted" }, "This is your listing."),
      el("div", { class: "row" }, el("a", { class: "btn accent", href: `/edit-listing.html?id=${l.id}` }, "Edit"),
        el("a", { class: "btn secondary", href: "/my-listings.html" }, "My listings")));
  } else if (l.status === "active") {
    side.replaceChildren(el("p", { class: "alert info" }, "Sending a request to the seller opens in the next release of TextSwap. Contact details stay private until the seller accepts."));
  } else {
    side.replaceChildren(el("p", { class: "alert info" }, "This book is not available right now."));
  }
  if (user && !l.is_owner) {
    side.append(el("details", {}, el("summary", {}, "Safety tips"),
      el("p", {}, "Meet in a public place such as a campus or library. Check the edition and condition before paying. Never share your home address.")));
  }
}
main();
