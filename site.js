const feedback = document.querySelector(".copy-feedback");
let latestRequest = 0;

for (const button of document.querySelectorAll("button[data-copy]")) {
  const command = document.getElementById(button.dataset.copy);

  if (!command || !feedback || !navigator.clipboard?.writeText) continue;

  button.hidden = false;
  button.addEventListener("click", async () => {
    const request = ++latestRequest;
    feedback.textContent = "";

    try {
      await navigator.clipboard.writeText(command.textContent);
      if (request === latestRequest) feedback.textContent = "Commands copied.";
    } catch (error) {
      console.warn("Could not copy Stedra commands.", error);
      if (request === latestRequest) {
        feedback.textContent = "Could not copy. Select the commands and copy them manually.";
      }
    }
  });
}

for (const card of document.querySelectorAll(".benefit-card")) {
  const button = card.querySelector(".benefit-flip");
  const front = card.querySelector(".benefit-front");
  const back = card.querySelector(".benefit-back");
  if (!button || !front || !back) continue;
  let pointerHover = false;
  let keyboardFocus = false;
  let manualState = null;

  function updateCard() {
    const flipped = manualState ?? (pointerHover || keyboardFocus);
    card.dataset.flipped = String(flipped);
    button.setAttribute("aria-expanded", String(flipped));
    button.textContent = flipped ? "Back to overview" : "Why this helps";
    front.setAttribute("aria-hidden", String(flipped));
    back.setAttribute("aria-hidden", String(!flipped));
  }

  card.addEventListener("pointerenter", (event) => {
    if (event.pointerType !== "mouse" && event.pointerType !== "pen") return;
    pointerHover = true;
    manualState = null;
    updateCard();
  });

  card.addEventListener("pointerleave", (event) => {
    if (event.pointerType !== "mouse" && event.pointerType !== "pen") return;
    pointerHover = false;
    if (!card.contains(document.activeElement)) keyboardFocus = false;
    manualState = null;
    updateCard();
  });

  card.addEventListener("focusin", (event) => {
    if (!event.target.matches(":focus-visible")) return;
    keyboardFocus = true;
    manualState = null;
    updateCard();
  });

  card.addEventListener("focusout", (event) => {
    if (card.contains(event.relatedTarget)) return;
    keyboardFocus = false;
    manualState = null;
    updateCard();
  });

  button.addEventListener("click", () => {
    const flipped = manualState ?? (pointerHover || keyboardFocus);
    manualState = !flipped;
    updateCard();
  });
}
