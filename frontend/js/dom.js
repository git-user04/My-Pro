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
