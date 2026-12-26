function startPromoVideo(video) {
  const status = document.querySelector("[data-promo-video-status]");
  const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");

  if (!("IntersectionObserver" in globalThis)) return;

  let observer;
  let isCentered = false;
  let manuallyPaused = false;
  let controllerPausePending = false;

  function reportPlaybackError(error) {
    if (error?.name === "AbortError") return;
    if (error?.name !== "NotAllowedError") {
      console.warn("Could not autoplay the Stedra promo video.", error);
    }
    if (!status) {
      console.warn("Promo video status element is missing.");
      return;
    }
    status.hidden = false;
    status.textContent = "Automatic playback was blocked. Use the video controls to start manually.";
  }

  function playMuted() {
    video.muted = true;
    video.play().then(() => {
      if (status) status.hidden = true;
    }).catch(reportPlaybackError);
  }

  function pauseAutomatically() {
    if (video.paused) return;
    controllerPausePending = true;
    video.pause();
  }

  function observeCenter() {
    if (reducedMotion.matches || document.hidden) return;
    observer?.disconnect();

    const margin = Math.round(window.innerHeight * 0.45);
    observer = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        const centered = entry.isIntersecting && !document.hidden;
        if (centered && !isCentered) {
          isCentered = true;
          if (!manuallyPaused) playMuted();
        } else if (!centered && isCentered) {
          isCentered = false;
          manuallyPaused = false;
          pauseAutomatically();
        }
      }
    }, { rootMargin: `-${margin}px 0px -${margin}px 0px` });
    observer.observe(video);
  }

  video.addEventListener("play", () => {
    manuallyPaused = false;
    if (status) status.hidden = true;
  });
  video.addEventListener("pause", () => {
    if (controllerPausePending) {
      controllerPausePending = false;
      return;
    }
    if (isCentered) manuallyPaused = true;
  });

  window.addEventListener("resize", observeCenter);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      isCentered = false;
      pauseAutomatically();
    } else {
      observeCenter();
    }
  });
  reducedMotion.addEventListener?.("change", (event) => {
    if (event.matches) {
      observer?.disconnect();
      observer = null;
      isCentered = false;
      pauseAutomatically();
    } else {
      observeCenter();
    }
  });

  observeCenter();
}

const promoVideo = document.querySelector(".promo-video video");
if (promoVideo) startPromoVideo(promoVideo);
