import { api } from "./api.js";
import { TERM_LABELS, el, termSelectOptions } from "./dom.js";
import { initLayout, showMessage } from "./layout.js";

const $ = (id) => document.getElementById(id);
const courseId = Number(new URLSearchParams(location.search).get("id"));
let user = null, course = null;

const msg = (kind, text) => showMessage($("msg"), kind, text);

async function act(fn) {
  try { const r = await fn(); if (r?.message) msg("ok", r.message); await loadBooks(); }
  catch (err) { msg("error", err.message); }
}

function entry(item, threshold) {
  const b = item.book;
  const meta = [b.author, b.edition && `${b.edition} edition`, b.isbn13 && `ISBN ${b.isbn13}`].filter(Boolean).join(" · ");
  const actions = [];
  if (user?.email_verified && item.status === "pending" && !item.added_by_me && !item.confirmed_by_me) {
    actions.push(el("button", { class: "btn accent small", type: "button",
      onclick: () => act(() => api(`/api/course-books/${item.id}/confirm`, { method: "POST" })) }, "Yes, this is right"));
  }
  if (item.confirmed_by_me) actions.push(el("span", { class: "muted" }, "You confirmed this"));
  if (item.added_by_me) actions.push(el("span", { class: "muted" }, "You added this"));
  if (user?.email_verified) {
    const reason = el("input", { type: "text", "aria-label": "What is wrong with this entry?", placeholder: "What is wrong?", maxlength: "500" });
    actions.push(el("details", {}, el("summary", {}, "Report a problem"),
      el("div", { class: "row" }, reason, el("button", { class: "btn secondary small", type: "button",
        onclick: () => act(() => api(`/api/course-books/${item.id}/flag`, { method: "POST", body: { reason: reason.value } })) }, "Send"))));
  }
  return el("li", { class: "list-item stack" },
    el("div", {},
      el("div", { class: "item-title" }, b.title),
      el("div", { class: "muted" }, meta)),
    el("div", { class: "badges" },
      el("span", { class: `badge ${item.requirement}` }, item.requirement === "required" ? "Required" : "Recommended"),
      item.status === "verified" ? el("span", { class: "badge verified" }, "Verified")
        : el("span", { class: "badge pending" }, `Pending ${item.confirm_count}/${threshold}`)),
    actions.length ? el("div", { class: "row" }, actions) : null);
}

async function loadBooks() {
  const data = await api(`/api/courses/${courseId}/books`);
  $("verified-list").replaceChildren(...data.verified.map((i) => entry(i, data.threshold)));
  $("pending-list").replaceChildren(...data.pending.map((i) => entry(i, data.threshold)));
  $("verified-empty").hidden = data.verified.length > 0;
  $("pending-section").hidden = data.pending.length === 0;
  $("threshold").textContent = data.threshold;
}

function wireAddBook() {
  const f = $("book-form");
  $("lookup").addEventListener("click", async () => {
    try {
      const r = await api(`/api/books/lookup?isbn=${encodeURIComponent(f.isbn.value)}`);
      if (r.found) {
        const b = r.book;
        f.elements.title.value = b.title; f.author.value = b.author || ""; f.edition.value = b.edition || "";
        msg("ok", r.source === "textswap" ? "This book is already in TextSwap." : "Details filled in from Open Library. Check them before saving.");
      } else if (!r.service_available) msg("info", "Book lookup is unavailable right now. Please type the details in.");
      else msg("info", "No match for that ISBN. Please type the details in.");
    } catch (err) { msg("error", err.message); }
  });
  f.addEventListener("submit", (e) => {
    e.preventDefault();
    act(async () => {
      const book = { title: f.elements.title.value, author: f.author.value, edition: f.edition.value, isbn: f.isbn.value || undefined };
      const r = await api(`/api/courses/${courseId}/books`, { method: "POST", body: { requirement: f.requirement.value, book } });
      f.reset();
      return r;
    });
  });
}

function wireMyCourse() {
  const season = $("term"); season.append(...termSelectOptions());
  $("year").value = new Date().getFullYear();
  $("mine-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("/api/me/courses", { method: "POST", body: { course_id: courseId, term_season: season.value, term_year: Number($("year").value) } });
      msg("ok", "Added to your courses."); $("mine-form").hidden = true; $("mine-done").hidden = false;
    } catch (err) { msg("error", err.message); }
  });
  if (course.in_my_courses) { $("mine-form").hidden = true; $("mine-done").hidden = false; }
}

async function main() {
  user = await initLayout();
  try { course = (await api(`/api/courses/${courseId}`)).course; }
  catch { $("title").textContent = "Course not found"; return; }
  document.title = `${course.course_code} | TextSwap`;
  $("title").textContent = `${course.course_code} · ${course.course_title}`;
  $("inst").textContent = course.institution_name;
  $("shop").href = `/search.html?course_id=${course.id}`;
  await loadBooks();

  if (user) wireMyCourse(); else $("mine-box").hidden = true;
  if (user?.email_verified) { $("add-book").hidden = false; wireAddBook(); }
  else if (user) { $("verify-note").hidden = false; }
  else { $("login-note").hidden = false; }
}
main();
