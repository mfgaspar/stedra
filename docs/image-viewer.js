const MAX_ZOOM = 8;
const ZOOM_STEP = 1.4;

function clampZoom(value) {
  // Snap back to an exact fit so repeated in/out steps end where they began.
  const zoom = Math.min(MAX_ZOOM, Math.max(1, value));
  return zoom < 1.01 ? 1 : zoom;
}

function fitWidth(stage, picture) {
  const width = Math.min(stage.width, stage.height * (picture.width / picture.height));
  return picture.scalable ? width : Math.min(width, picture.width);
}

function startImageViewer(dialog) {
  const image = dialog.querySelector("#image-viewer-image");
  const stage = dialog.querySelector(".image-viewer-stage");
  const closeButton = dialog.querySelector(".image-viewer-close");
  const zoomIn = dialog.querySelector("[data-zoom='in']");
  const zoomOut = dialog.querySelector("[data-zoom='out']");
  const reset = dialog.querySelector("[data-zoom='reset']");
  let opener;
  let zoom = 1;
  let drag;

  function draw() {
    if (!image.naturalWidth) return;
    const fit = fitWidth(
      { width: stage.clientWidth, height: stage.clientHeight },
      { width: image.naturalWidth, height: image.naturalHeight, scalable: image.src.endsWith(".svg") },
    );
    // Whole pixels below the fit avoid scrollbars from rounding.
    image.style.width = `${Math.floor(fit * zoom)}px`;
    reset.textContent = `${Math.round(zoom * 100)}%`;
    zoomOut.setAttribute("aria-disabled", String(zoom === 1));
    zoomIn.setAttribute("aria-disabled", String(zoom === MAX_ZOOM));
    stage.classList.toggle("is-zoomed", zoom > 1);
  }

  function setZoom(value, point) {
    const box = stage.getBoundingClientRect();
    const x = point?.clientX ?? box.left + box.width / 2;
    const y = point?.clientY ?? box.top + box.height / 2;
    const before = image.getBoundingClientRect();
    zoom = clampZoom(value);
    draw();
    // Keep the detail under the pointer in place while its size changes.
    const after = image.getBoundingClientRect();
    stage.scrollLeft += after.left + ((x - before.left) / before.width) * after.width - x;
    stage.scrollTop += after.top + ((y - before.top) / before.height) * after.height - y;
  }

  document.addEventListener("click", (event) => {
    if (!(event.target instanceof Element)) return;

    const link = event.target.closest("a[data-image-viewer]");
    if (!link || event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;

    const picture = link.querySelector("img");
    if (!picture) return;

    event.preventDefault();
    opener = link;
    zoom = 1;
    image.src = link.href;
    image.alt = picture.alt;
    dialog.showModal();
    draw();
    closeButton.focus();
  });

  image.addEventListener("load", draw);
  addEventListener("resize", () => { if (dialog.open) draw(); });
  zoomIn.addEventListener("click", () => setZoom(zoom * ZOOM_STEP));
  zoomOut.addEventListener("click", () => setZoom(zoom / ZOOM_STEP));
  reset.addEventListener("click", () => setZoom(1));
  image.addEventListener("dblclick", (event) => setZoom(zoom > 1 ? 1 : 2.5, event));

  // Trackpad pinches arrive as ctrl+wheel. A plain wheel still scrolls.
  stage.addEventListener("wheel", (event) => {
    if (!event.ctrlKey && !event.metaKey) return;
    event.preventDefault();
    setZoom(zoom * Math.exp(-event.deltaY / 200), event);
  }, { passive: false });

  // Touch already scrolls the stage; dragging is for a mouse.
  stage.addEventListener("pointerdown", (event) => {
    if (event.pointerType !== "mouse" || event.button !== 0 || zoom === 1) return;
    drag = { x: event.clientX, y: event.clientY, left: stage.scrollLeft, top: stage.scrollTop };
    stage.setPointerCapture(event.pointerId);
  });
  stage.addEventListener("pointermove", (event) => {
    if (!drag) return;
    stage.scrollLeft = drag.left + drag.x - event.clientX;
    stage.scrollTop = drag.top + drag.y - event.clientY;
  });
  for (const type of ["pointerup", "pointercancel"]) stage.addEventListener(type, () => { drag = undefined; });

  closeButton.addEventListener("click", () => dialog.close());
  dialog.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      event.preventDefault();
      dialog.close();
      return;
    }
    if (event.metaKey || event.ctrlKey || event.altKey) return;
    if (event.key === "+" || event.key === "=") setZoom(zoom * ZOOM_STEP);
    else if (event.key === "-") setZoom(zoom / ZOOM_STEP);
    else if (event.key === "0") setZoom(1);
  });
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
  dialog.addEventListener("close", () => {
    image.removeAttribute("src");
    image.alt = "";
    drag = undefined;
    if (opener?.isConnected) opener.focus();
    opener = undefined;
  });
}

const imageViewer = document.querySelector("#image-viewer");
if (typeof imageViewer?.showModal === "function") startImageViewer(imageViewer);
