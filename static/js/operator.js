(() => {
  const DEMO_QUERIES = {
    boiler: "افت فشار بخار و افزایش دمای دودکش بویلر شماره ۲ به ۲۵۰ درجه سانتی‌گراد",
    chiller: "نوسان رطوبت کلین‌روم و افزایش بار چیلر با خطر عبور از دیماند برق",
    dty: "پارگی مکرر نخ و لرزش غیرعادی دستگاه بعد از تغییر شیفت صبح",
    plc_guard: "خاموش شدن ناگهانی نمایشگر PLC اتاق کمپرسور مرکزی",
  };

  let user = FactoryAPI.getUser();
  if (user.role === "supervisor") {
    user = { ...user, role: "operator" };
  }

  let activePlan = null;
  let activeApprovalId = null;
  let activeApprovalStatus = null;
  let activeSupervisorNote = "";
  let activeSupervisorName = "";
  let deferredInstallPrompt = null;

  const userSubtitle = document.getElementById("op-user-subtitle");
  const engineBadge = document.getElementById("op-engine-badge");
  const queryEl = document.getElementById("op-query");
  const analyzeBtn = document.getElementById("op-analyze-btn");
  const resultsEl = document.getElementById("op-results-section");

  function syncUserUI() {
    userSubtitle.textContent = `${user.name} · ${FactoryAPI.ROLE_FA[user.role] || user.role}`;
    document.getElementById("op-prof-name").value = user.name;
    document.getElementById("op-prof-role").value = user.role === "technician" ? "technician" : "operator";
    document.getElementById("op-prof-unit").value = user.unit || "واحد تأسیسات و مهندسی انرژی";
  }

  function switchView(viewName, scrollTop = true) {
    ["diag", "capture", "profile"].forEach((v) => {
      document.getElementById(`view-op-${v}`).classList.toggle("hidden", v !== viewName);
      document.getElementById(`tab-op-${v}`).classList.toggle("active", v === viewName);
    });
    if (scrollTop) window.scrollTo({ top: 0, behavior: "smooth" });
  }

  document.querySelectorAll(".pwa-tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchView(btn.dataset.view, true));
  });

  // 3D Equipment Demo Cards
  document.querySelectorAll("#op-demo-grid .bento-card").forEach((card) => {
    card.addEventListener("click", () => {
      const id = card.dataset.demo;
      document.querySelectorAll("#op-demo-grid .bento-card").forEach((c) => c.classList.remove("active"));
      card.classList.add("active");
      queryEl.value = DEMO_QUERIES[id] || "";
      FactoryAPI.toast("سناریوی تجهیز انتخاب شد — روی «تحلیل مستند» بزنید.");
    });
  });

  // 1) Mount 3D Voice Widget for Fault Diagnosis
  VoiceWidget.mount({
    containerId: "op-voice-diag-mount",
    title: "گزارش صوتی خرابی (دست آزاد)",
    subtitle: "شروع ضبط را بزنید، خطا را بگویید و سپس «قطع ویس» را لمس کنید",
    onTranscript: async (text) => {
      queryEl.value = text;
    },
  });

  // 2) Mount 3D Voice Widget for Experience Capture (Auto-fills all experience fields!)
  VoiceWidget.mount({
    containerId: "op-voice-exp-mount",
    title: "ثبت صوتی تجربه پایان تعمیر (زیر ۳۰ ثانیه)",
    subtitle: "توضیح دهید مشکل چه بود و چطور رفع شد تا فیلدهای فرم خودکار پر شوند",
    onTranscript: async (text) => {
      const wrap = document.getElementById("op-voice-raw-wrap");
      const rawBox = document.getElementById("op-voice-raw-text");
      wrap.classList.remove("hidden");
      rawBox.innerHTML = `<strong>🎙️ متن شنیده‌شده:</strong> ${FactoryAPI.escapeHtml(text)}<br/><span style="color:#0F766E;">⏳ در حال تفکیک خودکار به عنوان، علائم و گام‌ها...</span>`;
      try {
        const res = await FactoryAPI.request("/api/kb/parse-experience", {
          method: "POST",
          body: { raw_text: text },
        });
        const p = res.parsed;
        document.getElementById("op-exp-eq").value = p.equipment || "تجهیز صنعتی";
        document.getElementById("op-exp-title").value = p.title || "";
        document.getElementById("op-exp-sym").value = p.symptoms || "";
        document.getElementById("op-exp-s1").value = p.step1 || text;
        document.getElementById("op-exp-s2").value = p.step2 || "";
        document.getElementById("op-exp-lock").checked = !!p.step2_requires_approval;
        rawBox.innerHTML = `<strong>🎙️ متن شنیده‌شده:</strong> ${FactoryAPI.escapeHtml(text)}<br/><strong>✅ فیلدهای فرم خودکار تکمیل شدند (${FactoryAPI.escapeHtml(p.engine_mode)}) — بررسی و ذخیره کنید.</strong>`;
        FactoryAPI.toast("🧠 فرم تجربه از روی صدای شما خودکار پر شد!");
      } catch (err) {
        document.getElementById("op-exp-s1").value = text;
        FactoryAPI.toast("متن ویس در گام ۱ قرار گرفت.", "warn");
      }
    },
  });

  // Run Diagnosis + Auto-Scroll Down to Results
  async function runDiagnosis() {
    const q = queryEl.value.trim();
    if (!q) {
      FactoryAPI.toast("لطفاً شرح خرابی را وارد کنید.", "warn");
      return;
    }
    analyzeBtn.disabled = true;
    analyzeBtn.textContent = "⏳ در حال تحلیل مستند حافظه...";
    try {
      const data = await FactoryAPI.request("/api/diagnose", {
        method: "POST",
        body: { query: q, user_role: user.role, user_name: user.name },
      });
      activePlan = data.plan;
      activeApprovalId = null;
      activeApprovalStatus = null;
      activeSupervisorNote = "";
      activeSupervisorName = "";
      renderResults(true);
      FactoryAPI.toast("✅ تحلیل مستند تکمیل شد — نتایج پایین نمایش داده شد.");
      FactoryAPI.smoothScrollTo("op-results-section", "start");
    } catch (err) {
      FactoryAPI.toast(err.message, "err");
    } finally {
      analyzeBtn.disabled = false;
      analyzeBtn.textContent = "🔍 تحلیل مستند و دریافت چک‌لیست مجاز";
    }
  }

  analyzeBtn.addEventListener("click", runDiagnosis);

  function renderResults(showBanner = false) {
    if (!activePlan) {
      resultsEl.classList.add("hidden");
      return;
    }
    resultsEl.classList.remove("hidden");
    const p = activePlan;
    const esc = FactoryAPI.escapeHtml;

    let html = "";
    if (showBanner) {
      html += `
        <div class="results-ready-bar">
          <span>✅ تحلیل مستند تکمیل شد</span>
          <span style="font-size:0.76rem;">${esc(p.engine_mode)}</span>
        </div>
      `;
    }

    if (p.escalation_alert) {
      html += `<div class="alert-box alert-warn">🔒 ${esc(p.escalation_alert)}</div>`;
    }

    if (!p.found_solution) {
      html += `<div class="alert-box alert-err">⛔ ${esc(p.probable_cause)}</div>`;
      resultsEl.innerHTML = html;
      return;
    }

    html += `
      <div class="diagnosis-box">
        <div style="font-weight:700;font-size:0.82rem;color:#0F766E;margin-bottom:0.25rem;">
          📌 تشخیص مستند · ${esc(p.equipment)} (تخمین زمان رفع: ~${FactoryAPI.fmtNum(p.estimated_resolution_min)} دقیقه)
        </div>
        <div style="font-size:0.94rem;color:#0B1F3A;line-height:1.8;">${esc(p.probable_cause)}</div>
      </div>
    `;

    if (p.energy_impact) {
      const e = p.energy_impact;
      const cls = e.efficiency_drop_pct >= 3 ? "critical" : e.efficiency_drop_pct >= 1.5 ? "urgent" : "normal";
      html += `
        <div class="card" style="margin-bottom:0.9rem;">
          <div style="font-weight:900;font-size:0.95rem;margin-bottom:0.35rem;">⚡ ارزیابی مهندسی انرژی بویلر</div>
          <div class="energy-banner ${cls}" style="margin:0.35rem 0 0.7rem;">🚨 ${esc(e.priority)}</div>
          <div class="bento-grid-2">
            <div class="kpi-card" style="padding:0.7rem;">
              <div class="kpi-label">افت راندمان</div>
              <div class="kpi-val" style="font-size:1.22rem;">${e.efficiency_drop_pct}٪</div>
            </div>
            <div class="kpi-card" style="padding:0.7rem;">
              <div class="kpi-label">خسارت ماهانه سوخت</div>
              <div class="kpi-val" style="font-size:1.1rem;">${FactoryAPI.fmtNum(e.monthly_loss_toman)} ت</div>
            </div>
          </div>
        </div>
      `;
    }

    html += `<div style="display:flex;flex-direction:column;gap:0.5rem;margin-bottom:0.9rem;">`;
    p.citations.forEach((c) => {
      const isSop = c.type === "SOP رسمی";
      html += `
        <div class="cite-card ${isSop ? "sop" : "exp"}">
          <span class="tag ${isSop ? "tag-sop" : "tag-exp"}">${isSop ? "📘" : "🛠️"} ${esc(c.id)} — ${esc(c.type)}</span>
          <div style="font-weight:700;font-size:0.9rem;margin:0.3rem 0 0.15rem;">${esc(c.title)}</div>
          <div class="w-thin" style="font-size:0.78rem;">تاییدکننده: ${esc(c.verified_by)}</div>
        </div>
      `;
    });
    html += `</div>`;

    const hasLocked = p.authorized_steps.some((s) => s.status === "locked_pending_approval");
    html += `<div class="card" style="margin-bottom:0.9rem;">`;
    html += `<div style="font-weight:900;font-size:0.98rem;margin-bottom:0.65rem;">✅ چک‌لیست مراحل مجاز اجرا</div>`;

    p.authorized_steps.forEach((s) => {
      const isLocked = s.status === "locked_pending_approval";
      const isApproved = s.status === "approved";
      const isRejected = s.status === "rejected";
      const cls = isLocked ? "locked" : isApproved ? "unlocked" : isRejected ? "rejected" : "";
      const badge = isLocked
        ? `<span class="tag tag-pending">🔒 نیازمند تایید سرپرست</span>`
        : isApproved
        ? `<span class="tag tag-approved">🔓 تاییدشده (${esc(s.approved_by)})</span>`
        : isRejected
        ? `<span class="tag tag-rejected">❌ رد شده</span>`
        : `<span class="tag tag-sop">✅ مجاز</span>`;

      html += `
        <label class="check-item ${cls}">
          <input type="checkbox" ${isLocked || isRejected ? "disabled" : ""} />
          <div style="flex:1;">
            <div style="display:flex;align-items:center;justify-content:space-between;gap:0.4rem;flex-wrap:wrap;margin-bottom:0.2rem;">
              <strong style="font-size:0.84rem;">گام ${FactoryAPI.fmtNum(s.step_number)} (${esc(s.source_id)})</strong>
              ${badge}
            </div>
            <div style="font-size:0.87rem;line-height:1.7;">${esc(s.action)}</div>
          </div>
        </label>
      `;
    });

    if (p.needs_supervisor_approval) {
      html += `<div id="op-hitl-box" style="margin-top:0.85rem;padding-top:0.8rem;border-top:1px dashed #CBD5E1;">`;
      if (activeApprovalStatus === "pending") {
        html += `
          <div class="alert-box alert-warn" style="margin:0;">
            ⏳ <strong>درخواست زنده (${esc(activeApprovalId)}) به پنل سرپرست ارسال شد!</strong><br/>
            <span style="font-weight:400;font-size:0.82rem;">به محض کلیک سرپرست روی «تایید»، قفل گام‌های بالا به‌صورت خودکار و لحظه‌ای باز می‌شود.</span>
          </div>
        `;
      } else if (activeApprovalStatus === "approved") {
        html += `
          <div class="alert-box alert-ok" style="margin:0;">
            🔓 <strong>قفل توسط «${esc(activeSupervisorName)}» به‌صورت زنده باز شد!</strong>
            ${activeSupervisorNote ? `<div style="font-weight:400;font-size:0.82rem;margin-top:0.2rem;">پیام سرپرست: ${esc(activeSupervisorNote)}</div>` : ""}
          </div>
        `;
      } else if (activeApprovalStatus === "rejected") {
        html += `
          <div class="alert-box alert-err" style="margin:0;">
            ❌ <strong>درخواست توسط «${esc(activeSupervisorName)}» رد شد.</strong>
            ${activeSupervisorNote ? `<div style="font-weight:400;font-size:0.82rem;margin-top:0.2rem;">دلیل سرپرست: ${esc(activeSupervisorNote)}</div>` : ""}
          </div>
        `;
      } else if (hasLocked) {
        html += `
          <button id="op-req-unlock-btn" type="button" class="btn btn-amber btn-block" style="padding:0.75rem;">
            🔐 درخواست باز کردن قفل گام حساس از سرپرست (زنده)
          </button>
        `;
      }
      html += `</div>`;
    }

    html += `
      <div style="margin-top:0.75rem;">
        <button id="op-wo-btn" type="button" class="btn btn-block">📋 صدور و دانلود فرم دستورکار (.txt)</button>
      </div>
    </div>`;

    resultsEl.innerHTML = html;

    const reqBtn = document.getElementById("op-req-unlock-btn");
    if (reqBtn) reqBtn.addEventListener("click", sendLiveUnlockRequest);
    const woBtn = document.getElementById("op-wo-btn");
    if (woBtn) woBtn.addEventListener("click", generateAndDownloadWO);
  }

  async function sendLiveUnlockRequest() {
    if (!activePlan) return;
    const btn = document.getElementById("op-req-unlock-btn");
    if (btn) {
      btn.disabled = true;
      btn.textContent = "⏳ در حال ارسال به پنل سرپرست...";
    }
    try {
      const data = await FactoryAPI.request("/api/approvals", {
        method: "POST",
        body: {
          operator_name: user.name,
          operator_role: user.role,
          operator_unit: user.unit,
          plan: activePlan,
          energy_impact: activePlan.energy_impact,
        },
      });
      activeApprovalId = data.request.id;
      activeApprovalStatus = "pending";
      renderResults(false);
      FactoryAPI.toast("📡 درخواست زنده در صف تایید پنل سرپرست ثبت شد!");
    } catch (err) {
      FactoryAPI.toast(err.message, "err");
      if (btn) btn.disabled = false;
    }
  }

  async function generateAndDownloadWO() {
    if (!activePlan) return;
    try {
      const data = await FactoryAPI.request("/api/work-orders", {
        method: "POST",
        body: {
          operator_name: user.name,
          plan: activePlan,
          energy_impact: activePlan.energy_impact,
        },
      });
      FactoryAPI.downloadTextFile(`${data.work_order.id}.txt`, data.work_order.content);
      FactoryAPI.toast(`📋 دستورکار ${data.work_order.id} صادر و دانلود شد.`);
    } catch (err) {
      FactoryAPI.toast(err.message, "err");
    }
  }

  let lastSubmittedDraftId = null;

  FactoryAPI.connectEvents({
    draft_decided: (drf) => {
      if (lastSubmittedDraftId && drf.id === lastSubmittedDraftId) {
        const fb = document.getElementById("op-exp-feedback");
        if (drf.status === "verified") {
          FactoryAPI.toast(`🎉 تجربه شما تایید شد و با کد ${drf.published_kb_id} وارد حافظه زنده گردید!`);
          if (fb) {
            fb.innerHTML = `<div class="alert-box alert-ok">✅ <strong>تایید شد!</strong> تجربه شما توسط «${FactoryAPI.escapeHtml(drf.reviewed_by)}» بررسی و با کد رسمی <strong>${FactoryAPI.escapeHtml(drf.published_kb_id)}</strong> در حافظه زنده کارخانه منتشر شد.</div>`;
          }
        } else {
          FactoryAPI.toast(`❌ پیش‌نویس تجربه شما توسط ${drf.reviewed_by} رد شد.`, "err");
          if (fb) {
            fb.innerHTML = `<div class="alert-box alert-err">❌ پیش‌نویس توسط «${FactoryAPI.escapeHtml(drf.reviewed_by)}» رد شد. ${drf.review_note ? "توضیح: " + FactoryAPI.escapeHtml(drf.review_note) : ""}</div>`;
          }
        }
      }
    },
    approval_decided: (req) => {
      if (activeApprovalId && req.id === activeApprovalId) {
        activePlan = req.plan;
        activeApprovalStatus = req.status;
        activeSupervisorName = req.supervisor_name || "سرپرست فنی";
        activeSupervisorNote = req.supervisor_note || "";
        renderResults(false);
        if (req.status === "approved") {
          FactoryAPI.toast(`🔓 تایید زنده رسید! قفل توسط ${activeSupervisorName} باز شد.`);
        } else {
          FactoryAPI.toast(`❌ درخواست توسط ${activeSupervisorName} رد شد.`, "err");
        }
        FactoryAPI.smoothScrollTo("op-hitl-box", "center");
      }
    },
  });

  // Experience Capture Form
  document.getElementById("op-fill-exp-btn").addEventListener("click", () => {
    document.getElementById("op-exp-title").value = "تجربه رفع نوسان فشار بخار بویلر ۲ به دلیل گیرپاژ تله بخار کلکتور اصلی";
    document.getElementById("op-exp-sym").value = "نوسان فشار بخار، ضربه قوچ در لوله بخار، صدای تقه از کلکتور";
    document.getElementById("op-exp-s1").value = "بازرسی دمای ورودی و خروجی تله‌های بخار با ترمومتر لیزری و شناسایی تله مسدودشده.";
    document.getElementById("op-exp-s2").value = "ایزوله‌سازی خط فرعی، شست‌وشوی صافی قبل از تله بخار و بازگشت تدریجی به سرویس.";
  });

  document.getElementById("op-save-exp-btn").addEventListener("click", async () => {
    const title = document.getElementById("op-exp-title").value.trim();
    const symRaw = document.getElementById("op-exp-sym").value.trim();
    const s1 = document.getElementById("op-exp-s1").value.trim();
    const s2 = document.getElementById("op-exp-s2").value.trim();
    if (!title || !symRaw || !s1) {
      FactoryAPI.toast("لطفاً عنوان، علائم کلیدی و حداقل گام ۱ را پر کنید.", "warn");
      return;
    }
    const steps = [{ action: s1, requires_approval: false }];
    if (s2) steps.push({ action: s2, requires_approval: document.getElementById("op-exp-lock").checked });

    try {
      const res = await FactoryAPI.request("/api/kb/experience", {
        method: "POST",
        body: {
          equipment: document.getElementById("op-exp-eq").value.trim(),
          title,
          symptoms: symRaw.replaceAll("،", ",").split(",").map((x) => x.trim()).filter(Boolean),
          steps,
          verified_by: `${user.name} (ثبت میدانی اپراتور)`,
          avg_resolution_min: 12,
          allowed_roles: ["operator", "technician", "supervisor"],
          actor_name: user.name,
          actor_role: user.role,
        },
      });
      if (res.status === "draft") {
        lastSubmittedDraftId = res.id;
        document.getElementById("op-exp-feedback").innerHTML = `
          <div class="alert-box alert-warn">
            ⏳ <strong>پیش‌نویس تجربه (${FactoryAPI.escapeHtml(res.id)}) به صف تایید سرپرست ارسال شد!</strong><br/>
            <span style="font-weight:400;font-size:0.82rem;">برای جلوگیری از ورود اطلاعات اشتباه به حافظه کارخانه (Memory Poisoning Defense)، این تجربه بلافاصله پس از تایید سرپرست وارد نتایج جست‌وجو خواهد شد.</span>
          </div>
        `;
        FactoryAPI.toast(`🛡️ پیش‌نویس ${res.id} برای تایید سرپرست ارسال شد!`, "warn");
      } else {
        document.getElementById("op-exp-feedback").innerHTML = `
          <div class="alert-box alert-ok">
            ✅ تجربه جدید با کد <strong>${FactoryAPI.escapeHtml(res.id)}</strong> در حافظه زنده سازمان منتشر شد!
          </div>
        `;
        FactoryAPI.toast(`🧠 تجربه ${res.id} به حافظه زنده اضافه شد!`);
      }
    } catch (err) {
      FactoryAPI.toast(err.message, "err");
    }
  });

  // Profile Save
  document.getElementById("op-prof-save").addEventListener("click", () => {
    const name = document.getElementById("op-prof-name").value.trim();
    if (!name) return FactoryAPI.toast("نام نمی‌تواند خالی باشد.", "warn");
    user = {
      name,
      role: document.getElementById("op-prof-role").value,
      unit: document.getElementById("op-prof-unit").value,
    };
    FactoryAPI.saveUser(user);
    syncUserUI();
    FactoryAPI.toast("✅ مشخصات و سطح دسترسی ذخیره شد.");
  });

  // Compact Detached Floating Tour
  const OP_TOUR_KEY = "fm_op_tour_dismissed_v3";
  const OP_TOUR_STEPS = [
    {
      view: "diag",
      selector: "#op-demo-title",
      title: "انتخاب سریع قطعه دمو",
      body: "روی یکی از ۴ کارت سه‌بعدی تجهیزات لمس کنید تا گزارش خرابی آماده شود.",
    },
    {
      view: "diag",
      selector: "#op-voice-diag-mount-start",
      title: "ضبط و قطع ویس فارسی",
      body: "با «شروع ضبط» خطا را بگویید و بعد دکمه قرمز «قطع ویس» را لمس کنید (یا فایل صوتی آپلود نمایید).",
    },
    {
      view: "diag",
      selector: "#op-analyze-btn",
      title: "تحلیل مستند و قفل سرپرست",
      body: "پس از تحلیل، صفحه پایین می‌آید و می‌توانید درخواست زنده باز کردن قفل را به سرپرست بفرستید.",
    },
    {
      view: "capture",
      selector: "#op-voice-exp-mount-start",
      title: "ثبت صوتی تجربه پایان تعمیر",
      body: "با ویس توضیح دهید تا فرم خودکار پر شود؛ سپس به‌صورت پیش‌نویس امن (Draft) برای تایید سرپرست ارسال می‌گردد.",
    },
  ];

  function startOperatorTour() {
    FloatingTour.start({
      storageKey: OP_TOUR_KEY,
      steps: OP_TOUR_STEPS,
      onSwitchView: (v, sc) => switchView(v, sc),
    });
  }

  const welcomeModal = document.getElementById("welcome-modal");
  function showWelcome() {
    welcomeModal.classList.remove("hidden");
  }
  document.getElementById("welcome-start-btn").addEventListener("click", () => {
    welcomeModal.classList.add("hidden");
    sessionStorage.setItem("fm_welcome_shown", "1");
    if (!FloatingTour.isDismissed(OP_TOUR_KEY)) startOperatorTour();
  });
  document.getElementById("welcome-skip-btn").addEventListener("click", () => {
    welcomeModal.classList.add("hidden");
    sessionStorage.setItem("fm_welcome_shown", "1");
    FloatingTour.stop(true);
    localStorage.setItem(OP_TOUR_KEY, "1");
  });
  document.getElementById("op-replay-tour").addEventListener("click", () => {
    FloatingTour.reset(OP_TOUR_KEY);
    sessionStorage.removeItem("fm_welcome_shown");
    switchView("diag", true);
    showWelcome();
  });

  // PWA Install Prompt
  const installBtn = document.getElementById("pwa-install-btn");
  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    deferredInstallPrompt = e;
    installBtn.classList.remove("hidden");
  });
  installBtn.addEventListener("click", async () => {
    if (!deferredInstallPrompt) return;
    deferredInstallPrompt.prompt();
    await deferredInstallPrompt.userChoice;
    deferredInstallPrompt = null;
    installBtn.classList.add("hidden");
  });
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }

  syncUserUI();
  FactoryAPI.request("/api/health").then((h) => {
    engineBadge.textContent = h.engine.active_tier === "offline" ? "🟡 موتور مقید آفلاین" : `🟢 ${h.engine.active_tier.toUpperCase()}`;
  }).catch(() => {});

  if (!sessionStorage.getItem("fm_welcome_shown")) showWelcome();
})();
