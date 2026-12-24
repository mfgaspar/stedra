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
  // Inside a guide only rules and pictures move; the text never waits.
  ".docs-content h2",
  ".docs-figure",
  ".docs-diagram",
].join(", ");

function startReveals(root) {
  const observer = new IntersectionObserver((entries) => {
    // Content above the viewport was skipped by an anchor jump: show it too.
    const arriving = entries.filter((entry) => entry.isIntersecting || entry.boundingClientRect.bottom < 0);
    arriving.forEach(({ target }, order) => {
      target.style.setProperty("--reveal-delay", `${Math.min(order, 5) * 90}ms`);
      const picture = target.matches(".docs-figure, .docs-diagram") ? target.querySelector("img") : null;
      const reveal = () => target.classList.add("is-revealed");
      // Lazy pictures open once there is something to see, or to report as missing.
      if (picture && !picture.complete) {
        picture.loading = "eager";
        picture.addEventListener("load", reveal, { once: true });
        picture.addEventListener("error", reveal, { once: true });
      } else reveal();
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
