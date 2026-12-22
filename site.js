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
