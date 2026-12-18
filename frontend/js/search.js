import { api } from "./api.js";
import { CONDITION_LABELS, TERM_LABELS, el, listingCard } from "./dom.js";
import { initLayout } from "./layout.js";

const $ = (id) => document.getElementById(id);
const form = $("filters");
const FIELDS = ["q", "city", "min_price", "max_price", "term_season", "term_year", "sort"];

function readUrl() {
  const u = new URLSearchParams(location.search);
  for (const f of FIELDS) if (form.elements[f] && u.get(f) != null) form.elements[f].value = u.get(f);
  const conds = (u.get("condition") || "").split(",");
  form.querySelectorAll("input[name=condition]").forEach((c) => (c.checked = conds.includes(c.value)));
  return u;
}

function params(page) {
  const u = new URLSearchParams();
  for (const f of FIELDS) { const v = form.elements[f].value.trim(); if (v) u.set(f, v); }
  const conds = [...form.querySelectorAll("input[name=condition]:checked")].map((c) => c.value);
  if (conds.length) u.set("condition", conds.join(","));
  for (const k of ["course_id", "institution_id"]) { const v = new URLSearchParams(location.search).get(k); if (v) u.set(k, v); }
  if (page > 1) u.set("page", page);
  return u;
}

async function run(page = 1) {
  const u = params(page);
  history.replaceState(null, "", u.toString() ? `?${u}` : location.pathname);
  $("status").textContent = "Searching...";
  try {
    const r = await api(`/api/listings?${u}`);
    $("results").replaceChildren(...r.listings.map(listingCard));
    $("status").textContent = r.total ? `${r.total} book${r.total === 1 ? "" : "s"} found` : "";
    $("empty").hidden = r.total > 0;
    const nav = $("pager"); nav.replaceChildren();
    if (r.pages > 1) {
      nav.append(
        el("button", { class: "btn secondary small", type: "button", disabled: r.page <= 1, onclick: () => run(r.page - 1) }, "Previous"),
        el("span", { class: "muted" }, `Page ${r.page} of ${r.pages}`),
        el("button", { class: "btn secondary small", type: "button", disabled: r.page >= r.pages, onclick: () => run(r.page + 1) }, "Next"));
    }
  } catch (err) { $("status").textContent = err.message; }
}

function scopeChip(u) {
  const chip = $("scope");
  if (u.get("course_id") || u.get("institution_id")) {
    chip.hidden = false;
    chip.replaceChildren("Showing one course or college only. ",
      el("button", { class: "linklike", type: "button", onclick: () => { history.replaceState(null, "", location.pathname); chip.hidden = true; run(); } }, "Show everything"));
  }
}

async function main() {
  await initLayout();
  $("cond-group").append(...Object.entries(CONDITION_LABELS).map(([v, label]) =>
    el("label", { class: "check" }, el("input", { type: "checkbox", name: "condition", value: v }), el("span", {}, label))));
  form.elements.term_season.append(...Object.entries(TERM_LABELS).map(([v, l]) => el("option", { value: v }, l)));
  const u = readUrl();
  scopeChip(u);
  form.addEventListener("submit", (e) => { e.preventDefault(); run(1); });
  form.addEventListener("reset", () => setTimeout(() => run(1)));
  await run(Number(u.get("page")) || 1);
}
main();
