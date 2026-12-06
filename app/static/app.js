(function () {
  // Theme persistence (Nothing OS Light default + Dark toggle)
  const root = document.documentElement;
  const saved = localStorage.getItem("rt_theme");
  if (saved === "dark") root.setAttribute("data-theme", "dark");

  const toggleBtn = document.getElementById("themeToggle");
  if (toggleBtn) {
    toggleBtn.addEventListener("click", () => {
      const next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
      if (next === "dark") root.setAttribute("data-theme", "dark");
      else root.removeAttribute("data-theme");
      localStorage.setItem("rt_theme", next);
    });
  }

  // Telegram Alert Modal
  const alertModal = document.getElementById("alertModal");
  const modalQuery = document.getElementById("alertModalQuery");
  const closeAlertBtn = document.getElementById("closeAlertModal");
  const alertForm = document.getElementById("alertForm");
  const alertStatus = document.getElementById("alertStatus");

  document.querySelectorAll("[data-open-alert]").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (modalQuery) modalQuery.textContent = btn.getAttribute("data-query") || "Все города РФ";
      if (alertStatus) alertStatus.textContent = "";
      if (alertModal) alertModal.classList.add("open");
    });
  });

  if (closeAlertBtn && alertModal) {
    closeAlertBtn.addEventListener("click", () => alertModal.classList.remove("open"));
    alertModal.addEventListener("click", (e) => {
      if (e.target === alertModal) alertModal.classList.remove("open");
    });
  }

  if (alertForm && alertStatus) {
    alertForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const handle = alertForm.querySelector("input[name='tg']")?.value?.trim();
      if (!handle) return;
      alertStatus.textContent = `✓ Радар настроен для ${handle}. Уведомления придут через 15 мин после новых постов.`;
      alertForm.reset();
    });
  }

  // PRO Paywall Modal & Freemium (20 free -> PRO unlimited) Demo
  const proModal = document.getElementById("proModal");
  const closeProBtn = document.getElementById("closeProModal");
  const activateProBtn = document.getElementById("activateProDemo");
  const proStatusBadge = document.getElementById("proStatusBadge");
  const lockedWrap = document.getElementById("lockedWrap");
  const quotaPlanLabel = document.getElementById("quotaPlanLabel");
  const quotaCounterText = document.getElementById("quotaCounterText");
  const quotaBarFill = document.getElementById("quotaBarFill");

  function applyProState(isPro) {
    if (lockedWrap) lockedWrap.classList.toggle("unlocked", isPro);
    if (proStatusBadge) proStatusBadge.style.display = isPro ? "inline-flex" : "none";
    if (quotaPlanLabel) quotaPlanLabel.textContent = isPro ? "PRO (БЕЗЛИМИТ)" : "FREE";
    if (isPro) {
      if (quotaCounterText) quotaCounterText.textContent = "ВСЕ ОБЪЯВЛЕНИЯ ОТКРЫТЫ";
      if (quotaBarFill) quotaBarFill.style.width = "100%";
      if (activateProBtn) activateProBtn.textContent = "ВЕРНУТЬСЯ В FREE-РЕЖИМ (ЛИМИТ 20)";
    } else {
      if (activateProBtn) activateProBtn.textContent = "ОТКРЫТЬ ВСЕ ОБЪЯВЛЕНИЯ (ДЕМО PRO) →";
    }
  }

  let isPro = localStorage.getItem("rt_pro_demo") === "1";
  applyProState(isPro);

  document.querySelectorAll("[data-open-pro]").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (proModal) proModal.classList.add("open");
    });
  });

  if (closeProBtn && proModal) {
    closeProBtn.addEventListener("click", () => proModal.classList.remove("open"));
    proModal.addEventListener("click", (e) => {
      if (e.target === proModal) proModal.classList.remove("open");
    });
  }

  document.querySelectorAll(".plan-card").forEach((card) => {
    card.addEventListener("click", () => {
      document.querySelectorAll(".plan-card").forEach((c) => c.classList.remove("active"));
      card.classList.add("active");
    });
  });

  if (activateProBtn) {
    activateProBtn.addEventListener("click", () => {
      isPro = !isPro;
      localStorage.setItem("rt_pro_demo", isPro ? "1" : "0");
      applyProState(isPro);
      if (proModal) proModal.classList.remove("open");
    });
  }

  // Instant text search filter across visible cards
  const searchInput = document.getElementById("quickTextSearch");
  if (searchInput) {
    const freeCards = Array.from(document.querySelectorAll("#freeListingsGrid .post-card"));
    const countEl = document.getElementById("visibleListingsCount");
    searchInput.addEventListener("input", (e) => {
      const q = e.target.value.trim().toLowerCase();
      let visible = 0;
      freeCards.forEach((card) => {
        const txt = (card.dataset.text || "").toLowerCase();
        const show = !q || txt.includes(q);
        card.style.display = show ? "" : "none";
        if (show) visible++;
      });
      if (countEl) countEl.textContent = String(visible);
    });
  }
})();
