const docsView = (() => {
  // A page has a choice only when it changes something there; elsewhere everything shows.
  const control = document.querySelector(".docs-view");
  const osControl = document.querySelector(".docs-os");
  const note = document.querySelector(".docs-filter-note");
  const docsRoot = new URL("./", new URL(document.getElementById("main").dataset.docsHome, location.href));
  const viewStorageKey = `stedra-docs-view:${docsRoot.pathname}`;
  const osStorageKey = `stedra-docs-os:${docsRoot.pathname}`;
  const allowedViews = new Set(["all", "app", "cli"]);
  const allowedOS = new Set(["all", "windows", "macos", "linux"]);
  const filePreview = location.protocol === "file:";
  const parameters = new URL(location.href).searchParams;
  const linkedView = parameters.get("view");
  const linkedOS = parameters.get("os");
  function readPreference(key, allowed, parameter, description) {
    if (filePreview || allowed.has(parameter)) return undefined;
    try {
      const saved = localStorage.getItem(key);
      return allowed.has(saved) ? saved : undefined;
    } catch (error) {
      console.warn(`Could not read the saved ${description} preference.`, error);
      return undefined;
    }
  }
  const savedView = readPreference(viewStorageKey, allowedViews, linkedView, "documentation view");
  const savedOS = readPreference(osStorageKey, allowedOS, linkedOS, "operating system");
  let view = allowedViews.has(linkedView) ? linkedView : savedView ?? "all";
  let os = allowedOS.has(linkedOS) ? linkedOS : savedOS ?? "all";
  let carryView = allowedViews.has(linkedView) || Boolean(savedView);
  let carryOS = allowedOS.has(linkedOS) || Boolean(savedOS);

  function matches(audience, operatingSystems = []) {
    const matchesAudience = !control || view === "all" || audience === "shared" || audience === view;
    const matchesOS = !osControl || os === "all" || operatingSystems.length === 0 || operatingSystems.includes(os);
    return matchesAudience && matchesOS;
  }

  function searchText(section) {
    const platformText = section.os_text ?? {};
    const selectedText = !osControl || os === "all" ? Object.values(platformText) : [platformText[os] ?? ""];
    return [section.text, ...selectedText].filter(Boolean).join(" ");
  }

  function href(value) {
    if (value.startsWith("#")) return value;
    const url = new URL(value, location.href);
    if (!url.href.startsWith(docsRoot.href) || !url.pathname.endsWith(".html")) return value;
    if (carryView) url.searchParams.set("view", view);
    if (carryOS) url.searchParams.set("os", os);
    return url.href;
  }

  function update() {
    let target;
    try {
      target = document.getElementById(decodeURIComponent(location.hash.slice(1)));
    } catch (error) {
      if (!(error instanceof URIError)) throw error;
    }
    const linkedScopes = new Set();
    for (let element = target; element; element = element.parentElement) {
      if (element.matches(".docs-scoped-section, [data-doc-os]")) linkedScopes.add(element);
    }
    const revealed = [...linkedScopes].some(scope => scope.hidden);
    for (const element of document.querySelectorAll("[data-doc-audience]")) {
      element.hidden = !linkedScopes.has(element) && !matches(element.dataset.docAudience);
    }
    for (const element of document.querySelectorAll("[data-doc-os]")) {
      const systems = element.dataset.docOs.split(/\s+/).filter(Boolean);
      element.hidden = !linkedScopes.has(element) && !matches("shared", systems);
    }
    for (const group of document.querySelectorAll(".docs-catalogue > div")) {
      group.hidden = !group.querySelector("li:not([hidden])");
    }
    for (const link of document.querySelectorAll("a[href]")) {
      link.setAttribute("href", href(link.getAttribute("href")));
    }
    if (revealed) target.scrollIntoView();
    describe();
  }

  function show(fieldset, value) {
    if (!fieldset) return;
    fieldset.querySelector(`input[value="${value}"]`).checked = true;
    fieldset.hidden = false;
  }

  function describe() {
    if (!note) return;
    const parts = [];
    if (control && view !== "all") {
      const other = view === "app" ? "CLI" : "app";
      const guides = document.querySelectorAll(".docs-catalogue li[hidden]").length;
      const sections = [...document.querySelectorAll(".docs-scoped-section[hidden]")]
        .filter(section => section.querySelector(".docs-section-audience")).length;
      const count = guides || sections;
      const kind = `${guides ? "guide" : "section"}${count === 1 ? " is" : "s are"}`;
      if (count) parts.push(`${count} ${other}-only ${kind} hidden.`);
    }
    if (osControl && document.querySelector("[data-doc-os][hidden]")) parts.push("Steps for other systems are hidden.");
    note.firstElementChild.textContent = parts.join(" ");
    note.hidden = !parts.length;
  }

  show(control, view);
  show(osControl, os);
  update();
  window.addEventListener("hashchange", update);
  function selectFilter(event, allowed, storageKey, parameter, description, save) {
    if (!allowed.has(event.target.value)) return;
    save(event.target.value);
    if (parameter === "view") carryView = true;
    else carryOS = true;
    if (!filePreview) {
      try {
        localStorage.setItem(storageKey, event.target.value);
      } catch (error) {
        console.warn(`Could not save the ${description} preference. It will still follow document links.`, error);
      }
    }
    const url = new URL(location.href);
    url.searchParams.set(parameter, event.target.value);
    try {
      history.replaceState(null, "", url);
    } catch (error) {
      if (!filePreview || error.name !== "SecurityError") throw error;
      console.warn("This browser cannot update the file preview URL. The view will still follow document links.", error);
    }
    update();
    document.dispatchEvent(new Event("docs-view-change"));
  }
  control?.addEventListener("change", event => {
    selectFilter(event, allowedViews, viewStorageKey, "view", "documentation view", value => { view = value; });
  });
  osControl?.addEventListener("change", event => {
    selectFilter(event, allowedOS, osStorageKey, "os", "operating system", value => { os = value; });
  });

  note?.querySelector("button").addEventListener("click", () => {
    for (const fieldset of [control, osControl]) {
      const all = fieldset?.querySelector("input[value='all']");
      if (!all || all.checked) continue;
      all.checked = true;
      all.dispatchEvent(new Event("change", { bubbles: true }));
    }
    // The button hides with its note, so keep the keyboard where the choice is.
    (control ?? osControl).querySelector("input:checked").focus();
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

  return { href, matches, searchText };
})();
