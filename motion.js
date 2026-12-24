// Content stays visible unless this script runs and the visitor accepts motion.
const REVEAL_TARGETS = [
  ".section-intro",
  ".workflow-list > li",
  ".per-step",
  ".app-intro",
  ".app-figure",
  ".quickstart > div:first-child",
  ".code-card",
  ".benefits h2",
  ".benefit",
  ".docs-start li",
  ".docs-catalogue li",
  // Inside a guide only section rules move; text and pictures never wait.
  ".docs-content h2",
].join(", ");

function startReveals(root) {
  const observer = new IntersectionObserver((entries) => {
    // Content above the viewport was skipped by an anchor jump: show it too.
    const arriving = entries.filter((entry) => entry.isIntersecting || entry.boundingClientRect.bottom < 0);
    arriving.forEach(({ target }, order) => {
      target.style.setProperty("--reveal-delay", `${Math.min(order, 5) * 90}ms`);
      target.classList.add("is-revealed");
      observer.unobserve(target);
    });
  }, { rootMargin: "0px 0px -12% 0px" });

  root.classList.add("has-reveals");
  for (const target of document.querySelectorAll(REVEAL_TARGETS)) {
    target.classList.add("reveal");
    observer.observe(target);
  }
}

if ("IntersectionObserver" in globalThis && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
  startReveals(document.documentElement);
}
