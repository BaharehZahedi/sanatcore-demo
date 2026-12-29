window.FloatingTour = (() => {
  let steps = [];
  let currentIndex = 0;
  let storageKey = "fm_tour_dismissed";
  let onSwitchView = null;
  let popoverEl = null;
  let activeTarget = null;
  let running = false;

  function ensurePopover() {
    if (popoverEl) return popoverEl;
    popoverEl = document.createElement("div");
    popoverEl.className = "tour-popover hidden";
    popoverEl.setAttribute("data-placement", "bottom");
    popoverEl.innerHTML = `
      <div class="tour-popover-arrow"></div>
      <div class="tour-pop-top">
        <span class="tour-pop-badge" id="tp-badge"></span>
        <div class="tour-pop-dots" id="tp-dots"></div>
      </div>
      <div class="tour-pop-title" id="tp-title"></div>
      <p class="tour-pop-body" id="tp-body"></p>
      <div class="tour-pop-actions">
        <button type="button" class="tour-btn-next" id="tp-next">فهمیدم ←</button>
        <button type="button" class="tour-btn-skip" id="tp-skip">دیگر نشانم نده</button>
      </div>
    `;
    document.body.appendChild(popoverEl);

    popoverEl.querySelector("#tp-next").addEventListener("click", next);
    popoverEl.querySelector("#tp-skip").addEventListener("click", () => stop(true));

    window.addEventListener("resize", reposition);
    window.addEventListener("scroll", reposition, { passive: true });
    return popoverEl;
  }

  function clearHighlight() {
    if (activeTarget) {
      activeTarget.classList.remove("tour-target-active");
      activeTarget = null;
    }
  }

  function reposition() {
    if (!running || !popoverEl || !activeTarget) return;
    const rect = activeTarget.getBoundingClientRect();
    const popW = popoverEl.offsetWidth || 292;
    const popH = popoverEl.offsetHeight || 168;
    const margin = 12;

    const spaceBelow = window.innerHeight - rect.bottom;
    const placement = spaceBelow >= popH + 22 || rect.top < popH + 22 ? "bottom" : "top";
    popoverEl.setAttribute("data-placement", placement);

    let top = placement === "bottom" ? rect.bottom + 14 : rect.top - popH - 14;
    top = Math.max(margin, Math.min(top, window.innerHeight - popH - margin));

    const targetCenterX = rect.left + rect.width / 2;
    let left = targetCenterX - popW / 2;
    left = Math.max(margin, Math.min(left, window.innerWidth - popW - margin));

    const arrowLeft = Math.max(22, Math.min(targetCenterX - left, popW - 22));
    popoverEl.style.setProperty("--arrow-left", `${arrowLeft}px`);
    popoverEl.style.top = `${top}px`;
    popoverEl.style.left = `${left}px`;
  }

  function showStep(idx) {
    if (idx < 0 || idx >= steps.length) {
      stop(true);
      return;
    }
    currentIndex = idx;
    const step = steps[idx];
    ensurePopover();
    clearHighlight();

    if (step.view && typeof onSwitchView === "function") {
      onSwitchView(step.view, false);
    }

    setTimeout(() => {
      const target = document.querySelector(step.selector);
      if (!target) {
        if (idx + 1 < steps.length) showStep(idx + 1);
        else stop(true);
        return;
      }

      activeTarget = target;
      target.classList.add("tour-target-active");
      target.scrollIntoView({ behavior: "smooth", block: "center", inline: "nearest" });

      const badge = popoverEl.querySelector("#tp-badge");
      const dots = popoverEl.querySelector("#tp-dots");
      const title = popoverEl.querySelector("#tp-title");
      const body = popoverEl.querySelector("#tp-body");
      const nextBtn = popoverEl.querySelector("#tp-next");

      badge.textContent = `راهنما · ${idx + 1} از ${steps.length}`;
      title.textContent = step.title;
      body.textContent = step.body;
      nextBtn.textContent = idx === steps.length - 1 ? "فهمیدم، پایان ✓" : "فهمیدم، بخش بعد ←";

      dots.innerHTML = steps
        .map((_, i) => {
          const cls = i === idx ? "active" : i < idx ? "done" : "";
          return `<span class="tour-pop-dot ${cls}"></span>`;
        })
        .join("");

      popoverEl.classList.remove("hidden");
      reposition();
      setTimeout(reposition, 320);
      setTimeout(reposition, 620);
    }, 90);
  }

  function next() {
    if (currentIndex + 1 >= steps.length) {
      stop(true);
      if (window.FactoryAPI) {
        window.FactoryAPI.toast("🎉 راهنمای تعاملی با موفقیت تمام شد!");
      }
      return;
    }
    showStep(currentIndex + 1);
  }

  function stop(persistDismiss = false) {
    running = false;
    clearHighlight();
    if (popoverEl) popoverEl.classList.add("hidden");
    if (persistDismiss) {
      localStorage.setItem(storageKey, "1");
    }
  }

  function isDismissed(key = storageKey) {
    return localStorage.getItem(key) === "1";
  }

  function reset(key = storageKey) {
    localStorage.removeItem(key);
  }

  function start(config) {
    steps = config.steps || [];
    storageKey = config.storageKey || "fm_tour_dismissed";
    onSwitchView = config.onSwitchView || null;
    if (!steps.length) return;
    running = true;
    showStep(0);
  }

  return { start, stop, next, isDismissed, reset };
})();
