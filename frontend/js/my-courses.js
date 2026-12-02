import { api } from "./api.js";
import { TERM_LABELS, el } from "./dom.js";
import { initLayout, showMessage } from "./layout.js";

const $ = (id) => document.getElementById(id);

async function load() {
  const { courses } = await api("/api/me/courses");
  $("list").replaceChildren(...courses.map((c) => el("li", { class: "list-item" },
    el("div", {},
      el("a", { class: "item-title", href: `/course.html?id=${c.course_id}` }, `${c.course_code} · ${c.course_title}`),
      el("div", { class: "muted" }, `${c.institution_name} · ${TERM_LABELS[c.term_season]} ${c.term_year}`)),
    el("div", { class: "badges" },
      el("span", { class: c.verified_count ? "badge verified" : "badge" }, `${c.verified_count} verified book${c.verified_count === 1 ? "" : "s"}`),
      el("button", { class: "btn secondary small", type: "button", "aria-label": `Remove ${c.course_code}`,
        onclick: async () => {
          try { await api(`/api/me/courses/${c.id}`, { method: "DELETE" }); await load(); }
          catch (err) { showMessage($("msg"), "error", err.message); }
        } }, "Remove"))))); 
  $("empty").hidden = courses.length > 0;
}

(async () => { if (await initLayout({ requireLogin: true })) await load(); })();
