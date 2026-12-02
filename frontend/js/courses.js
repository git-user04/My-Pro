import { api } from "./api.js";
import { debounce, el } from "./dom.js";
import { initLayout, showMessage } from "./layout.js";

const $ = (id) => document.getElementById(id);
let user = null;

function courseCard(c) {
  return el("li", { class: "list-item" },
    el("div", {},
      el("a", { class: "item-title", href: `/course.html?id=${c.id}` }, `${c.course_code} · ${c.course_title}`),
      el("div", { class: "muted" }, c.institution_name)),
    el("div", { class: "badges" },
      c.verified_count ? el("span", { class: "badge verified" }, `${c.verified_count} verified`) : null,
      c.pending_count ? el("span", { class: "badge pending" }, `${c.pending_count} pending`) : null,
      !c.verified_count && !c.pending_count ? el("span", { class: "badge" }, "No books yet") : null));
}

async function search() {
  const q = $("q").value.trim();
  const { courses } = await api(`/api/courses?q=${encodeURIComponent(q)}`);
  const list = $("results");
  list.replaceChildren(...courses.map(courseCard));
  $("empty").hidden = courses.length > 0;
}

// ---- add a course (institution first, with duplicate prevention)
async function resolveInstitution(name, force = false) {
  const r = await api("/api/institutions", { method: "POST", body: { name, force } });
  return r.institution.id;
}

function askAboutDuplicates(name, suggestions) {
  const box = $("dupe-box");
  box.replaceChildren(
    el("p", {}, `We already have institutions that look like "${name}". Is it one of these?`),
    ...suggestions.map((s) => el("button", { class: "btn secondary", type: "button",
      onclick: () => { $("institution").value = s.name; box.hidden = true; $("add-form").requestSubmit(); } }, s.name)),
    el("button", { class: "btn", type: "button",
      onclick: async () => { box.hidden = true; await submitCourse(true); } }, "No, create a new institution"));
  box.hidden = false;
}

async function submitCourse(force = false) {
  const msg = $("add-msg");
  msg.hidden = true;
  try {
    const name = $("institution").value.trim();
    const institution_id = await resolveInstitution(name, force);
    const r = await api("/api/courses", { method: "POST", body: {
      institution_id, course_code: $("code").value, course_title: $("title").value } });
    location.href = `/course.html?id=${r.course.id}`;
  } catch (err) {
    if (err.code === "possible_duplicate") askAboutDuplicates($("institution").value.trim(), err.extra.suggestions);
    else showMessage(msg, "error", err.message);
  }
}

async function main() {
  user = await initLayout();
  $("q").addEventListener("input", debounce(search));
  $("search-form").addEventListener("submit", (e) => { e.preventDefault(); search(); });
  await search();

  const panel = $("add-panel");
  if (!user) {
    panel.replaceChildren(el("p", {}, el("a", { href: "/login.html" }, "Log in"), " to add a course that is missing."));
  } else if (!user.email_verified) {
    panel.replaceChildren(el("p", { class: "alert info" }, "Verify your email to add courses and books."));
  } else {
    const dl = $("inst-list");
    $("institution").addEventListener("input", debounce(async () => {
      const { institutions } = await api(`/api/institutions?q=${encodeURIComponent($("institution").value)}&limit=8`);
      dl.replaceChildren(...institutions.map((i) => el("option", { value: i.name })));
    }));
    $("add-form").addEventListener("submit", (e) => { e.preventDefault(); submitCourse(false); });
  }
}
main();
