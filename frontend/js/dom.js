// Safe DOM builder: text is always set via textContent/append, never innerHTML.
export function el(tag, props = {}, ...kids) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") node.className = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (v !== false && v != null) node.setAttribute(k, v === true ? "" : v);
  }
  node.append(...kids.flat().filter((x) => x != null && x !== false));
  return node;
}

export const TERM_LABELS = { odd: "Odd semester", even: "Even semester", spring: "Spring", summer: "Summer", autumn: "Autumn", winter: "Winter" };

export function termSelectOptions() {
  return Object.entries(TERM_LABELS).map(([v, label]) => el("option", { value: v }, label));
}

export function debounce(fn, ms = 250) {
  let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); };
}

export const CONDITION_LABELS = { new: "New", like_new: "Like new", good: "Good", fair: "Fair", poor: "Poor" };

export function money(price, currency = "INR") {
  try { return new Intl.NumberFormat("en-IN", { style: "currency", currency, maximumFractionDigits: price % 1 ? 2 : 0 }).format(price); }
  catch { return `${currency} ${price}`; }
}

export function termLabel(season, year) {
  return season ? `${TERM_LABELS[season] || season} ${year}` : null;
}

export function listingCard(l) {
  const sub = [l.course?.code, termLabel(l.term_season, l.term_year)].filter(Boolean).join(" · ");
  return el("li", { class: "card-item" },
    el("a", { class: "thumb-link", href: `/listing.html?id=${l.id}`, "aria-label": `${l.book.title}, ${money(l.price, l.currency)}` },
      l.photo ? el("img", { src: `/uploads/${l.photo}`, alt: "", loading: "lazy" }) : el("div", { class: "thumb-empty" }, "No photo")),
    el("div", { class: "card-body" },
      el("a", { class: "item-title", href: `/listing.html?id=${l.id}` }, l.book.title),
      el("div", { class: "muted" }, l.book.author + (l.book.edition ? ` · ${l.book.edition} ed.` : "")),
      sub ? el("div", { class: "muted" }, sub) : null,
      el("div", { class: "price-row" },
        el("strong", { class: "price" }, money(l.price, l.currency)),
        el("span", { class: "badge" }, CONDITION_LABELS[l.condition])),
      el("div", { class: "muted small-text" }, `${l.seller.first_name} · ${l.seller.city}` +
        (l.seller.rating_count ? ` · ★ ${l.seller.rating_avg.toFixed(1)} (${l.seller.rating_count})` : ""))));
}

export const STATUS_LABELS = {
  pending: "Waiting for seller", queued: "In the queue", accepted: "Accepted", declined: "Declined",
  cancelled: "Cancelled", expired: "Expired", completed: "Completed",
};
export function statusBadge(status) {
  const cls = status === "accepted" || status === "completed" ? "verified" : ["pending", "queued"].includes(status) ? "pending" : "";
  return el("span", { class: `badge ${cls}` }, STATUS_LABELS[status] || status);
}
export function when(iso) {
  return iso ? new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : "";
}
