"use strict";
const get = id => document.getElementById(id);
const menu = document.querySelector(".menu");
function showMenu(open) {
  get("guide").classList.toggle("open", open);
  menu.setAttribute("aria-expanded", String(open));
}
document.body.classList.add("enhanced");
menu.hidden = false;
menu.onclick = () => showMenu(menu.getAttribute("aria-expanded") !== "true");
document.addEventListener("keydown", e => {
  if (e.key === "Escape" && get("guide").classList.contains("open")) {
    showMenu(false);
    menu.focus();
  }
});
const links = Array.from(document.querySelectorAll("nav a"));
for (const link of links) link.onclick = () => showMenu(false);
function currentSection() {
  const last = document.documentElement.scrollHeight - (scrollY + innerHeight) < 3;
  const active = last ? links.at(-1) : links.filter(link =>
    get(link.hash.slice(1)).getBoundingClientRect().top < 115).at(-1) || links[0];
  links.forEach(link => {
    if (link === active) link.setAttribute("aria-current", "location");
    else link.removeAttribute("aria-current");
  });
}
window.addEventListener("scroll", currentSection, {passive: true});
currentSection();

const options = document.querySelector(".options");
options.hidden = false;
for (const button of options.children) {
  button.onclick = () => {
    for (const choice of options.children) {
      choice.setAttribute("aria-pressed", String(choice === button));
      get(choice.getAttribute("aria-controls")).hidden = choice !== button;
    }
  };
}
options.firstElementChild.click();

for (const copy of document.querySelectorAll(".copy")) {
  copy.hidden = false;
  copy.onclick = async () => {
    const src = copy.nextElementSibling;
    try {
      await navigator.clipboard.writeText(src.textContent);
      copy.textContent = "Copied";
    } catch {
      const range = document.createRange();
      range.selectNodeContents(src);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      copy.textContent = "Selected";
    }
    setTimeout(() => { copy.textContent = "Copy"; }, 2400);
  };
}

// Demonstration only. Authoritative receipts come from the sandbox RPC.
const demo = new Map();
const statusLine = get("status");
const initial = statusLine.textContent;
get("reset").onclick = () => {
  demo.clear();
  statusLine.textContent = initial;
  get("fixture").selectedIndex = get("channel").selectedIndex = 0;
};
get("submit").onclick = () => {
  const fixture = get("fixture").value;
  const channel = get("channel").value;
  if (demo.has(fixture) && demo.get(fixture) !== channel) {
    statusLine.textContent = "Conflict. Original source preserved. Review the existing receipt.";
    return;
  }
  const action = demo.has(fixture) ? "Replayed" : "Recorded";
  const result = fixture === "invoice" ? "syn-shipment-001 / intake" : "syn-shipment-002 / blocked";
  demo.set(fixture, channel);
  statusLine.textContent = [action, result, channel].join(" / ");
};
