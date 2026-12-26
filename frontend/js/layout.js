import { api, currentUser, resetCsrf } from "./api.js";

// Renders the nav for guests / signed-in users. Returns the user (or null).
export async function initLayout({ requireLogin = false, redirectIfLoggedIn = false } = {}) {
  const user = await currentUser();
  if (requireLogin && !user) { location.href = "/login.html"; return null; }
  if (redirectIfLoggedIn && user) { location.href = "/dashboard.html"; return user; }

  const nav = document.getElementById("nav");
  if (nav) {
    nav.replaceChildren();
    const add = (text, href, cls, id) => {
      const a = document.createElement("a"); a.textContent = text; a.href = href; if (cls) a.className = cls; if (id) a.id = id; nav.append(a);
    };
    if (user) {
      add("Browse", "/search.html");
      add("Sell a book", "/sell.html");
      add("My listings", "/my-listings.html");
      add("Requests", "/requests.html");
      add("Courses", "/courses.html");
      add("Alerts", "/notifications.html", "", "alerts-link");
      add("Account", "/dashboard.html");
      const out = document.createElement("button");
      out.className = "btn secondary"; out.type = "button"; out.textContent = "Log out";
      out.addEventListener("click", async () => { await api("/api/auth/logout", { method: "POST" }); resetCsrf(); location.href = "/"; });
      nav.append(out);
    } else {
      add("Browse", "/search.html");
      add("Courses", "/courses.html");
      add("Log in", "/login.html");
      add("Create account", "/register.html", "btn accent");
    }
  }
  if (user && nav) {
    api("/api/me/notifications?limit=1").then(({ unread_count }) => {
      const link = document.getElementById("alerts-link");
      if (link && unread_count) {
        const b = document.createElement("span"); b.className = "count"; b.textContent = unread_count > 99 ? "99+" : unread_count;
        b.setAttribute("aria-label", `${unread_count} unread`); link.append(" ", b);
      }
    }).catch(() => {});
  }
  return user;
}

export function showMessage(el, kind, text) {
  el.className = `alert ${kind}`; el.textContent = text; el.hidden = false;
}
