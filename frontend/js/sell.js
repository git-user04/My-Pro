import { api } from "./api.js";
import { debounce, el, termSelectOptions } from "./dom.js";
import { initLayout, showMessage } from "./layout.js";

const $ = (id) => document.getElementById(id);
const state = { step: 1, book: null, course: null, files: [], confirmDup: false };
const TOTAL = 4, MAX_PHOTOS = 4, MAX_BYTES = 2 * 1024 * 1024;
const msg = (kind, text) => showMessage($("msg"), kind, text);

function show(n) {
  state.step = n;
  document.querySelectorAll("[data-step]").forEach((s) => (s.hidden = Number(s.dataset.step) !== n));
  $("stepper").textContent = `Step ${n} of ${TOTAL}`;
  $("msg").hidden = true;
  document.querySelector(`[data-step="${n}"] h2`)?.focus();
}

function validate(n) {
  if (n === 1 && !state.book) return "Pick the book you are selling.";
  if (n === 2 && state.course && (!$("term").value || !$("year").value)) return "Choose the semester and year for this course.";
  if (n === 3) {
    const price = $("price").value;
    if (price === "" || Number(price) < 0) return "Enter a price (use 0 to give it away).";
    if (!$("condition").value) return "Choose the condition.";
    if ($("meetup_area").value.trim().length < 2) return "Enter a meetup area, like a campus gate or library.";
  }
  if (n === 4 && state.files.length < 1) return "Add at least one photo.";
  return null;
}

// ---- step 1: book
function pickBook(b) {
  state.book = b;
  $("book-picked").replaceChildren(el("strong", {}, b.title), ` by ${b.author}`, b.edition ? ` · ${b.edition} edition` : "",
    b.isbn13 ? ` · ISBN ${b.isbn13}` : "");
  $("book-picked").hidden = false;
}
async function searchBooks() {
  const q = $("book-q").value.trim();
  if (q.length < 2) return $("book-results").replaceChildren();
  const { books } = await api(`/api/books?q=${encodeURIComponent(q)}&limit=8`);
  $("book-results").replaceChildren(...books.map((b) => el("li", {},
    el("button", { class: "pick", type: "button", onclick: () => pickBook(b) },
      el("strong", {}, b.title), el("span", { class: "muted" }, ` ${b.author}${b.edition ? " · " + b.edition + " ed." : ""}`)))));
  if (!books.length) $("book-results").replaceChildren(el("li", { class: "muted" }, "No match. Add it below."));
}
function wireNewBook() {
  const f = $("new-book");
  $("lookup").addEventListener("click", async () => {
    try {
      const r = await api(`/api/books/lookup?isbn=${encodeURIComponent(f.elements.isbn.value)}`);
      if (r.found) { const b = r.book; f.elements.title.value = b.title; f.elements.author.value = b.author || ""; f.elements.edition.value = b.edition || ""; }
      else msg("info", r.service_available ? "No match for that ISBN. Type the details in." : "Lookup is unavailable right now. Type the details in.");
    } catch (err) { msg("error", err.message); }
  });
  f.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const body = { title: f.elements.title.value, author: f.elements.author.value, edition: f.elements.edition.value || undefined, isbn: f.elements.isbn.value || undefined };
      pickBook((await api("/api/books", { method: "POST", body })).book);
      $("add-book-details").open = false; $("msg").hidden = true;
    } catch (err) { msg("error", err.message); }
  });
}

// ---- step 2: course
async function searchCourses() {
  const q = $("course-q").value.trim();
  if (q.length < 2) return $("course-results").replaceChildren();
  const { courses } = await api(`/api/courses?q=${encodeURIComponent(q)}&limit=8`);
  $("course-results").replaceChildren(...courses.map((c) => el("li", {},
    el("button", { class: "pick", type: "button", onclick: () => {
      state.course = c; $("course-picked").textContent = `${c.course_code} · ${c.course_title} (${c.institution_name})`;
      $("course-picked").hidden = false; $("term-fields").hidden = false; } },
      el("strong", {}, c.course_code), el("span", { class: "muted" }, ` ${c.course_title} · ${c.institution_name}`)))));
  if (!courses.length) $("course-results").replaceChildren(el("li", { class: "muted" }, el("a", { href: "/courses.html" }, "Add the course"), " first, or skip this step."));
}

// ---- step 4: photos
function renderPhotos() {
  $("previews").replaceChildren(...state.files.map((f, i) => el("li", { class: "preview" },
    el("img", { src: URL.createObjectURL(f), alt: `Selected photo ${i + 1}` }),
    el("button", { class: "btn secondary small", type: "button", onclick: () => { state.files.splice(i, 1); renderPhotos(); } }, "Remove"))));
  $("photo-count").textContent = `${state.files.length} of ${MAX_PHOTOS} photos`;
}
function addFiles(list) {
  for (const f of list) {
    if (!["image/jpeg", "image/png"].includes(f.type)) { msg("error", `${f.name}: use a JPG or PNG.`); continue; }
    if (f.size > MAX_BYTES) { msg("error", `${f.name} is over 2 MB.`); continue; }
    if (state.files.length >= MAX_PHOTOS) { msg("error", "You can add up to 4 photos."); break; }
    state.files.push(f);
  }
  renderPhotos();
}

async function publish() {
  const btn = $("publish"); btn.disabled = true;
  const fd = new FormData();
  fd.set("book_id", state.book.id);
  if (state.course) { fd.set("course_id", state.course.id); fd.set("term_season", $("term").value); fd.set("term_year", $("year").value); }
  for (const k of ["price", "currency", "condition", "meetup_area", "description"]) fd.set(k, $(k).value);
  if (state.confirmDup) fd.set("confirm_duplicate", "true");
  state.files.forEach((f) => fd.append("photos", f));
  try {
    const r = await api("/api/listings", { method: "POST", body: fd });
    location.href = `/listing.html?id=${r.id}`;
  } catch (err) {
    if (err.code === "duplicate_listing") {
      const box = $("dupe-box");
      box.replaceChildren(el("p", {}, err.message), el("div", { class: "row" },
        el("a", { class: "btn secondary", href: `/listing.html?id=${err.extra.listing_id}` }, "View my existing listing"),
        el("button", { class: "btn accent", type: "button", onclick: () => { state.confirmDup = true; box.hidden = true; publish(); } }, "List another copy")));
      box.hidden = false;
    } else msg("error", err.message);
  } finally { btn.disabled = false; }
}

async function main() {
  const user = await initLayout({ requireLogin: true });
  if (!user) return;
  if (!user.email_verified) { $("wizard").hidden = true; $("unverified").hidden = false; return; }
  $("term").append(...termSelectOptions());
  $("year").value = new Date().getFullYear();
  $("book-q").addEventListener("input", debounce(searchBooks));
  $("course-q").addEventListener("input", debounce(searchCourses));
  wireNewBook();
  $("photos").addEventListener("change", (e) => { addFiles(e.target.files); e.target.value = ""; });
  document.querySelectorAll("[data-next]").forEach((b) => b.addEventListener("click", () => {
    const problem = validate(state.step);
    if (problem) return msg("error", problem);
    show(state.step + 1);
  }));
  document.querySelectorAll("[data-back]").forEach((b) => b.addEventListener("click", () => show(state.step - 1)));
  $("skip-course").addEventListener("click", () => { state.course = null; $("course-picked").hidden = true; $("term-fields").hidden = true; show(3); });
  $("publish").addEventListener("click", () => { const p = validate(4); if (p) return msg("error", p); publish(); });
  show(1);
}
main();
