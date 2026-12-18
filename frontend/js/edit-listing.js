import { api } from "./api.js";
import { el } from "./dom.js";
import { initLayout, showMessage } from "./layout.js";

const $ = (id) => document.getElementById(id);
const id = Number(new URLSearchParams(location.search).get("id"));
const msg = (k, t) => showMessage($("msg"), k, t);

async function load() {
  const l = (await api(`/api/listings/${id}`)).listing;
  if (!l.is_owner) { location.href = `/listing.html?id=${id}`; return; }
  $("book").textContent = `${l.book.title} · ${l.book.author}`;
  const f = $("edit-form");
  f.elements.price.value = l.price; f.elements.currency.value = l.currency; f.elements.condition.value = l.condition;
  f.elements.meetup_area.value = l.meetup_area; f.elements.description.value = l.description || "";
  $("photos-now").replaceChildren(...l.photos.map((p) => el("li", { class: "preview" },
    el("img", { src: p.url, alt: "Current photo" }),
    el("button", { class: "btn secondary small", type: "button", onclick: async () => {
      try { await api(`/api/listings/${id}/photos/${p.id}`, { method: "DELETE" }); await load(); msg("ok", "Photo removed."); }
      catch (err) { msg("error", err.message); } } }, "Remove"))));
  $("add-photos").hidden = l.photos.length >= 4;
  return l;
}

async function main() {
  if (!(await initLayout({ requireLogin: true }))) return;
  try { await load(); } catch { $("book").textContent = "Listing not found"; return; }
  $("edit-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = e.target.elements;
    try {
      await api(`/api/listings/${id}`, { method: "PUT", body: {
        price: f.price.value, currency: f.currency.value, condition: f.condition.value,
        meetup_area: f.meetup_area.value, description: f.description.value } });
      msg("ok", "Saved.");
    } catch (err) { msg("error", err.message); }
  });
  $("photo-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData();
    for (const file of $("new-photos").files) fd.append("photos", file);
    try { await api(`/api/listings/${id}/photos`, { method: "POST", body: fd }); $("new-photos").value = ""; await load(); msg("ok", "Photos added."); }
    catch (err) { msg("error", err.message); }
  });
}
main();
