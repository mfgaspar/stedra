for (const anchor of document.querySelectorAll("a[href]")) {
  const url = new URL(anchor.href, location.href);

  if (!["http:", "https:"].includes(url.protocol) || url.origin === location.origin) continue;

  anchor.target = "_blank";
  anchor.relList.add("noopener", "noreferrer");
}
