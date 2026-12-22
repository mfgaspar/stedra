const dialog = document.querySelector("#image-viewer");
const image = dialog?.querySelector("#image-viewer-image");
const closeButton = dialog?.querySelector(".image-viewer-close");
let opener;

if (dialog && image && closeButton && typeof dialog.showModal === "function") {
  document.addEventListener("click", event => {
    if (!(event.target instanceof Element)) return;

    const link = event.target.closest("a[data-image-viewer]");
    if (!link || event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;

    const screenshot = link.querySelector("img") ?? link.closest(".docs-figure")?.querySelector("img");
    if (!screenshot) return;

    event.preventDefault();
    opener = link;
    image.src = link.href;
    image.alt = screenshot.alt;
    dialog.showModal();
    closeButton.focus();
  });

  closeButton.addEventListener("click", () => dialog.close());
  dialog.addEventListener("keydown", event => {
    if (event.key !== "Escape") return;
    event.preventDefault();
    dialog.close();
  });
  dialog.addEventListener("click", event => {
    if (event.target === dialog) dialog.close();
  });
  dialog.addEventListener("close", () => {
    image.removeAttribute("src");
    image.alt = "";
    if (opener?.isConnected) opener.focus();
    opener = undefined;
  });
}
