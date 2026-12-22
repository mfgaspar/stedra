const docsView = (() => {
  const control = document.querySelector(".docs-view");
  const docsRoot = new URL("./", new URL(control.dataset.docsHome, location.href));
  const storageKey = `stedra-docs-view:${docsRoot.pathname}`;
  const allowed = new Set(["all", "app", "cli"]);
  const filePreview = location.protocol === "file:";
  const linked = new URL(location.href).searchParams.get("view");
  let saved;
  if (!filePreview && !allowed.has(linked)) {
    try {
      saved = localStorage.getItem(storageKey);
    } catch (error) {
      console.warn("Could not read the saved documentation view.", error);
    }
  }
  let view = allowed.has(linked) ? linked : allowed.has(saved) ? saved : "all";
  let carryView = allowed.has(linked) || allowed.has(saved);

  function matches(audience) {
    return view === "all" || audience === "shared" || audience === view;
  }

  function href(value) {
    if (value.startsWith("#")) return value;
    const url = new URL(value, location.href);
    if (!url.href.startsWith(docsRoot.href) || !url.pathname.endsWith(".html")) return value;
    if (!carryView) return value;
    url.searchParams.set("view", view);
    return url.href;
  }

  function update() {
    let target;
    try {
      target = document.getElementById(decodeURIComponent(location.hash.slice(1)));
    } catch (error) {
      if (!(error instanceof URIError)) throw error;
    }
    const linkedSection = target?.closest(".docs-scoped-section");
    const revealed = linkedSection?.hidden;
    for (const element of document.querySelectorAll("[data-doc-audience]")) {
      element.hidden = element !== linkedSection && !matches(element.dataset.docAudience);
    }
    for (const group of document.querySelectorAll(".docs-sidebar > div, .docs-catalogue > div")) {
      group.hidden = !group.querySelector("li:not([hidden])");
    }
    for (const link of document.querySelectorAll("a[href]")) {
      link.setAttribute("href", href(link.getAttribute("href")));
    }
    if (revealed) target.scrollIntoView();
    for (const link of document.querySelectorAll(".docs-toc a")) {
      if (target && link.hash === location.hash) link.setAttribute("aria-current", "location");
      else link.removeAttribute("aria-current");
    }
  }

  control.querySelector(`input[value="${view}"]`).checked = true;
  control.hidden = false;
  update();
  window.addEventListener("hashchange", update);
  control.addEventListener("change", event => {
    if (!allowed.has(event.target.value)) return;
    view = event.target.value;
    carryView = true;
    if (!filePreview) {
      try {
        localStorage.setItem(storageKey, view);
      } catch (error) {
        console.warn("Could not save the documentation view. It will still follow document links.", error);
      }
    }
    const url = new URL(location.href);
    url.searchParams.set("view", view);
    try {
      history.replaceState(null, "", url);
    } catch (error) {
      if (!filePreview || error.name !== "SecurityError") throw error;
      console.warn("This browser cannot update the file preview URL. The view will still follow document links.", error);
    }
    update();
    document.dispatchEvent(new Event("docs-view-change"));
  });

  const searchForm = document.querySelector(".docs-guide-search");
  if (searchForm) {
    searchForm.hidden = false;
    searchForm.addEventListener("submit", event => {
      event.preventDefault();
      const input = searchForm.elements.q;
      const query = input.value.trim();
      if (!query) {
        input.value = "";
        input.reportValidity();
        return;
      }
      const target = new URL(searchForm.action);
      target.searchParams.set("q", query);
      target.hash = "docs-query";
      location.assign(href(target.href));
    });
  }

  for (const [selector, breakpoint] of [
    [".docs-browse", "(min-width: 861px)"],
    [".docs-toc", "(min-width: 731px)"],
  ]) {
    const disclosure = document.querySelector(selector);
    if (!disclosure) continue;
    const media = matchMedia(breakpoint);
    const sync = () => { disclosure.open = media.matches; };
    sync();
    media.addEventListener("change", sync);
  }

  return { href, matches };
})();
