/**
 * Kidareh homepage — accessible, lightweight hero carousel.
 * Vanilla JS only; each slide enters from the right, holds centered,
 * then exits left when the next slide arrives.
 */
(() => {
  const visual = document.getElementById("homePromoVisual");
  if (!visual) return;

  const slides = Array.from(visual.querySelectorAll("[data-promo-slide]"));
  const dots = Array.from(visual.querySelectorAll("[data-promo-dot]"));
  const previousButton = visual.querySelector("[data-promo-prev]");
  const nextButton = visual.querySelector("[data-promo-next]");
  const pauseButton = visual.querySelector("[data-promo-pause]");
  if (slides.length < 2 || dots.length !== slides.length) return;

  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  // On small screens the hero shows one static message: no rotation, no swipe between hidden slides.
  const compactMedia = window.matchMedia("(max-width: 760px)");
  const CYCLE_MS = 5200;
  const EXIT_MS = 780;
  let active = Math.max(0, slides.findIndex((slide) => slide.classList.contains("is-active")));
  let timer = null;
  let manuallyPaused = false;
  let focusStopped = false;
  let pointerPaused = false;
  let pointerInteraction = false;
  let onScreen = true;
  let touchStartX = null;

  function syncSlides() {
    slides.forEach((slide, index) => {
      const isActive = index === active;
      slide.setAttribute("aria-hidden", String(!isActive));
      // aria-hidden alone does not remove links in off-screen slides from tab order.
      slide.inert = !isActive;
    });
    dots.forEach((dot, index) => dot.setAttribute("aria-current", String(index === active)));
  }

  function renderPauseButton() {
    if (!pauseButton) return;
    const paused = manuallyPaused || focusStopped || reduceMotion.matches;
    pauseButton.hidden = reduceMotion.matches;
    pauseButton.setAttribute("aria-pressed", String(paused));
    pauseButton.textContent = paused ? "ادامه حرکت" : "توقف حرکت";
    pauseButton.setAttribute("aria-label", paused ? "ادامه پخش خودکار پیام‌ها" : "توقف پخش خودکار پیام‌ها");
  }

  function show(next) {
    const index = (next + slides.length) % slides.length;
    if (index === active) return;

    const previous = active;
    const focusWasInsidePrevious = slides[previous].contains(document.activeElement);
    slides[previous].classList.remove("is-active");
    slides[previous].classList.add("is-exiting");

    active = index;
    slides[active].classList.remove("is-exiting");
    slides[active].classList.add("is-active");
    syncSlides();
    if (focusWasInsidePrevious) dots[active].focus({ preventScroll: true });

    window.setTimeout(() => slides[previous].classList.remove("is-exiting"), reduceMotion.matches ? 0 : EXIT_MS);
  }

  function stop() {
    if (timer !== null) {
      window.clearInterval(timer);
      timer = null;
    }
  }

  function shouldRun() {
    return !reduceMotion.matches
      && !compactMedia.matches
      && !manuallyPaused
      && !focusStopped
      && !pointerPaused
      && onScreen
      && !document.hidden;
  }

  function start() {
    stop();
    if (shouldRun()) timer = window.setInterval(() => show(active + 1), CYCLE_MS);
  }

  function navigate(next) {
    if (compactMedia.matches) return;
    show(next);
    start();
  }

  syncSlides();
  dots.forEach((dot, index) => dot.addEventListener("click", () => navigate(index)));
  previousButton?.addEventListener("click", () => navigate(active - 1));
  nextButton?.addEventListener("click", () => navigate(active + 1));

  pauseButton?.addEventListener("click", () => {
    if (manuallyPaused || focusStopped) {
      manuallyPaused = false;
      focusStopped = false;
    } else {
      manuallyPaused = true;
    }
    renderPauseButton();
    start();
  });

  // Keyboard focus stops rotation until the visitor explicitly restarts it.
  visual.addEventListener("focusin", () => {
    if (pointerInteraction) return;
    focusStopped = true;
    stop();
    renderPauseButton();
  });

  visual.addEventListener("pointerdown", () => { pointerInteraction = true; }, { passive: true });
  window.addEventListener("pointerup", () => { pointerInteraction = false; }, { passive: true });
  window.addEventListener("pointercancel", () => { pointerInteraction = false; }, { passive: true });

  // Hover pauses motion so visitors can comfortably read the current message.
  visual.addEventListener("mouseenter", () => {
    pointerPaused = true;
    stop();
  });
  visual.addEventListener("mouseleave", () => {
    pointerPaused = false;
    start();
  });

  visual.addEventListener("keydown", (event) => {
    if (event.key === "ArrowLeft") { event.preventDefault(); navigate(active + 1); }
    if (event.key === "ArrowRight") { event.preventDefault(); navigate(active - 1); }
  });

  visual.addEventListener("touchstart", (event) => {
    touchStartX = event.changedTouches[0]?.clientX ?? null;
    stop();
  }, { passive: true });
  visual.addEventListener("touchend", (event) => {
    const endX = event.changedTouches[0]?.clientX;
    if (touchStartX !== null && typeof endX === "number") {
      const delta = endX - touchStartX;
      if (Math.abs(delta) > 45) navigate(active + (delta < 0 ? 1 : -1));
    }
    touchStartX = null;
    start();
  }, { passive: true });
  visual.addEventListener("touchcancel", () => { touchStartX = null; start(); }, { passive: true });

  document.addEventListener("visibilitychange", start);
  reduceMotion.addEventListener?.("change", () => {
    renderPauseButton();
    start();
  });
  compactMedia.addEventListener?.("change", () => {
    // Coming from a wide layout, land on the first message the compact view shows.
    if (compactMedia.matches) show(0);
    renderPauseButton();
    start();
  });
  if ("IntersectionObserver" in window) {
    const observer = new IntersectionObserver((entries) => {
      onScreen = Boolean(entries[0]?.isIntersecting);
      start();
    }, { threshold: 0.15 });
    observer.observe(visual);
  }

  renderPauseButton();
  start();
})();
