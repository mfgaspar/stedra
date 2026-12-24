// Helpers for reading a guide: where you are, the way back up, and copying code.
const CODE_LANGUAGES = "pre > code:not(.language-mermaid)";

// The current section is the last heading that has reached the reading line.
function currentSection(tops, line) {
  let current = -1;
  tops.forEach((top, index) => { if (top <= line) current = index; });
  return current;
}

function startReading(root) {
  const topLink = document.querySelector(".docs-top");
  const toc = document.querySelector(".docs-toc");
  const links = toc ? [...toc.querySelectorAll("a[href^='#']")] : [];
  const entries = links
    .map((link) => ({ link, heading: document.getElementById(decodeURIComponent(link.hash.slice(1))) }))
    .filter(({ heading }) => heading);
  let active;

  function update() {
    const scrollable = root.scrollHeight - innerHeight;
    topLink.classList.toggle("is-shown", scrollY > innerHeight * .8);
    topLink.style.setProperty("--read", scrollable > 0 ? Math.min(1, scrollY / scrollable) : 0);

    // Sections hidden by the App/CLI and OS choices have no place on the page.
    const visible = entries.filter(({ heading }) => heading.offsetParent);
    let index = currentSection(visible.map(({ heading }) => heading.getBoundingClientRect().top), innerHeight * .25);
    if (scrollable > 0 && scrollY >= scrollable - 2) index = visible.length - 1;
    const next = visible[index]?.link;
    if (next === active) return;
    active?.removeAttribute("aria-current");
    toc.querySelector(".is-current")?.classList.remove("is-current");
    active = next;
    if (!active) return;
    active.setAttribute("aria-current", "location");
    active.closest(".docs-toc nav > ul > li").classList.add("is-current");
    // Keep the outline's own scroll in step without moving the page.
    const box = toc.getBoundingClientRect();
    const place = active.getBoundingClientRect();
    if (place.top < box.top) toc.scrollTop -= box.top - place.top + 24;
    else if (place.bottom > box.bottom) toc.scrollTop += place.bottom - box.bottom + 24;
  }

  let queued = false;
  function schedule() {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; update(); });
  }
  addEventListener("scroll", schedule, { passive: true });
  addEventListener("resize", schedule);
  document.addEventListener("docs-view-change", schedule);
  update();
}

function addCopyButtons() {
  if (!navigator.clipboard?.writeText) return;
  for (const code of document.querySelectorAll(`.docs-content ${CODE_LANGUAGES}`)) {
    const block = document.createElement("div");
    block.className = "docs-code";
    code.parentElement.replaceWith(block);
    const button = document.createElement("button");
    button.type = "button";
    button.className = "docs-copy";
    button.textContent = "Copy";
    const status = document.createElement("span");
    status.className = "docs-assistive";
    status.setAttribute("role", "status");
    block.append(code.parentElement, button, status);
    let reset;
    button.addEventListener("click", async () => {
      clearTimeout(reset);
      try {
        await navigator.clipboard.writeText(code.textContent.trimEnd());
        button.textContent = "Copied";
        status.textContent = "Code copied.";
      } catch (error) {
        console.warn("Could not copy the code.", error);
        button.textContent = "Select it";
        status.textContent = "Could not copy. Select the code and copy it manually.";
      }
      reset = setTimeout(() => { button.textContent = "Copy"; status.textContent = ""; }, 2000);
    });
  }
}

if (globalThis.document) {
  addCopyButtons();
  startReading(document.documentElement);
}
