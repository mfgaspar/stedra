const form = document.querySelector(".docs-search");
const input = document.getElementById("docs-query");
const status = document.getElementById("search-status");
const results = document.getElementById("search-results");
const button = form.querySelector("button");
const limit = 12;
let latestSearch = 0;
let submittedQuery = "";

function loadSearchIndex() {
  if (globalThis.stedraDocsIndex) return Promise.resolve(globalThis.stedraDocsIndex);

  // A local file preview can load a script, but browser fetch cannot read its files.
  return new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = "./search-index.js";
    script.addEventListener("load", () => {
      if (Array.isArray(globalThis.stedraDocsIndex)) resolve(globalThis.stedraDocsIndex);
      else reject(new Error("Search index is missing."));
      script.remove();
    }, {once: true});
    script.addEventListener("error", () => {
      script.remove();
      reject(new Error("Could not load the search index script."));
    }, {once: true});
    document.head.append(script);
  });
}

function termsFor(query) {
  return [...new Set(query.toLowerCase().match(/[\p{L}\p{N}_-]+/gu) ?? [])];
}

function excerpt(text, terms) {
  const lower = text.toLowerCase();
  const positions = terms.map(term => lower.indexOf(term)).filter(position => position >= 0);
  const start = positions.length ? Math.max(0, Math.min(...positions) - 48) : 0;
  const end = start + 180;
  return `${start ? "…" : ""}${text.slice(start, end).trim()}${text.length > end ? "…" : ""}`;
}

async function searchDocs(query) {
  const currentSearch = ++latestSearch;
  submittedQuery = query;
  results.replaceChildren();
  const terms = termsFor(query);
  if (!terms.length) {
    button.disabled = false;
    status.textContent = query ? "Enter a word or command to search." : "";
    return;
  }

  button.disabled = true;
  status.textContent = "Searching…";
  try {
    const index = await loadSearchIndex();
    if (currentSearch !== latestSearch) return;
    const matches = [];
    for (const section of index) {
      if (!docsView.matches(section.audience)) continue;
      const title = section.title.toLowerCase();
      const heading = section.heading.toLowerCase();
      const visibleText = docsView.searchText(section);
      const text = visibleText.toLowerCase();
      let total = 0;
      for (const term of terms) {
        const score = heading.includes(term) ? 5 : title.includes(term) ? 3 : text.includes(term) ? 1 : 0;
        if (!score) {
          total = 0;
          break;
        }
        total += score;
      }
      if (total) matches.push({section, total, visibleText});
    }

    matches.sort((a, b) => b.total - a.total);
    for (const {section, visibleText} of matches.slice(0, limit)) {
      const item = document.createElement("li");
      const link = document.createElement("a");
      const preview = document.createElement("p");
      link.href = docsView.href(section.url);
      link.textContent = section.heading ? `${section.title} — ${section.heading}` : section.title;
      const audience = document.createElement("span");
      audience.className = "docs-audience";
      audience.textContent = section.audience === "app" ? "App (UI)" : section.audience === "cli" ? "CLI" : "Shared";
      preview.textContent = excerpt(visibleText, terms);
      item.append(link, audience, preview);
      results.append(item);
    }

    status.textContent = matches.length > limit ? `Showing ${limit} of ${matches.length} matching sections.` :
      matches.length === 1 ? "1 matching section." :
      matches.length ? `${matches.length} matching sections.` : "No matching sections. Try a shorter search.";
  } catch (error) {
    if (currentSearch !== latestSearch) return;
    console.error("Could not search the Stedra docs.", error);
    status.textContent = "Search is unavailable. Try again or browse the guides below.";
  } finally {
    if (currentSearch === latestSearch) button.disabled = false;
  }
}

form.hidden = false;
input.value = new URLSearchParams(location.search).get("q")?.slice(0, input.maxLength) ?? "";
if (input.value) searchDocs(input.value.trim());
document.addEventListener("docs-view-change", () => {
  if (submittedQuery) searchDocs(submittedQuery);
});

form.addEventListener("submit", event => {
  event.preventDefault();
  if (button.disabled) return;
  const query = input.value.trim();
  if (location.protocol !== "file:") {
    const url = new URL(location.href);
    if (query) url.searchParams.set("q", query);
    else url.searchParams.delete("q");
    history.replaceState(null, "", url);
  }
  searchDocs(query);
});
