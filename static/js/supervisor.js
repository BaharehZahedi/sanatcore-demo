window.SupApp = (() => {
  const DEMO_QUERIES = {
    boiler: "افت فشار بخار و افزایش دمای دودکش بویلر شماره ۲ به ۲۵۰ درجه سانتی‌گراد",
    chiller: "نوسان رطوبت کلین‌روم و افزایش بار چیلر با خطر عبور از دیماند برق",
    dty: "پارگی مکرر نخ و لرزش غیرعادی دستگاه بعد از تغییر شیفت صبح",
    plc_guard: "خاموش شدن ناگهانی نمایشگر PLC اتاق کمپرسور مرکزی",
  };

  let user = FactoryAPI.getUser();
  if (!user.name || user.name === "علی محمدی") {
    user = { name: "مهندس کاظمی", role: "supervisor", unit: user.unit || "واحد تأسیسات و مهندسی انرژی" };
  } else {
    user.role = "supervisor";
  }

  let activePlan = null;
  let liveEnergy = null;
  let currentReportPeriod = "weekly";
  let activeGovSubtab = "drafts";

  function syncHeaderUser() {
    document.getElementById("hero-user-pill").textContent = `👨‍💼 ${user.name} (سرپرست فنی)`;
    document.getElementById("sup-hero-welcome").textContent = `🏭 پلتفرم سازمانی On-Premise · خوش آمدید، ${user.name}`;
    document.getElementById("sup-prof-name").value = user.name;
    document.getElementById("sup-prof-unit").value = user.unit || "واحد تأسیسات و مهندسی انرژی";
  }

  function switchGovSubtab(sub) {
    activeGovSubtab = sub;
    document.getElementById("gov-pane-drafts").classList.toggle("hidden", sub !== "drafts");
    document.getElementById("gov-pane-steps").classList.toggle("hidden", sub !== "steps");
    document.getElementById("subtab-drafts").classList.toggle("btn-primary", sub === "drafts");
    document.getElementById("subtab-steps").classList.toggle("btn-primary", sub === "steps");
  }

  document.querySelectorAll("#gov-subtabs button").forEach((b) => {
    b.addEventListener("click", () => switchGovSubtab(b.dataset.sub));
  });

  function switchView(viewName, scrollTop = true) {
    ["home", "approvals", "analytics", "diag", "kb", "reports", "settings"].forEach((v) => {
      document.getElementById(`view-sup-${v}`).classList.toggle("hidden", v !== viewName);
      const navBtn = document.getElementById(`nav-${v}`);
      if (navBtn) navBtn.classList.toggle("btn-primary", v === viewName);
    });
    if (viewName === "approvals") {
      loadDrafts();
      loadApprovals();
      loadAudit();
    } else if (viewName === "analytics") {
      loadAnalytics();
    } else if (viewName === "kb") {
      loadKB();
    } else if (viewName === "reports") {
      loadReportPreview(currentReportPeriod);
    } else if (viewName === "settings") {
      loadSettings();
    }
    if (scrollTop) window.scrollTo({ top: 0, behavior: "smooth" });
  }

  document.querySelectorAll(".nav-btn").forEach((b) => {
    b.addEventListener("click", () => switchView(b.dataset.view, true));
  });

  // ============================================================================
  // Health & Live Badges
  // ============================================================================
  async function loadHealth() {
    try {
      const h = await FactoryAPI.request("/api/health");
      document.getElementById("sup-engine-label").textContent = h.engine.active_label;
      document.getElementById("hero-engine-pill").textContent = `🟢 ${h.engine.active_label}`;
      document.getElementById("hero-kb-pill").textContent = `📚 ${FactoryAPI.fmtNum(h.kb_total)} سند تاییدشده`;

      const totalGov = h.pending_governance_total || 0;
      document.getElementById("kpi-pending").textContent = FactoryAPI.fmtNum(totalGov);
      document.getElementById("kpi-kb-total").textContent = `${FactoryAPI.fmtNum(h.kb_total)} سند`;
      document.getElementById("kpi-sop").textContent = `${FactoryAPI.fmtNum(h.sop_count)} مورد`;
      document.getElementById("kpi-exp").textContent = `${FactoryAPI.fmtNum(h.exp_count)} مورد`;

      const dot = document.getElementById("sup-engine-dot");
      dot.classList.toggle("amber", h.engine.active_tier === "offline");

      const navBadge = document.getElementById("nav-pending-badge");
      navBadge.textContent = totalGov;
      navBadge.classList.toggle("hidden", totalGov === 0);

      const bDrafts = document.getElementById("badge-drafts-cnt");
      bDrafts.textContent = h.pending_drafts || 0;
      bDrafts.classList.toggle("hidden", (h.pending_drafts || 0) === 0);

      const bSteps = document.getElementById("badge-steps-cnt");
      bSteps.textContent = h.pending_approvals || 0;
      bSteps.classList.toggle("hidden", (h.pending_approvals || 0) === 0);
    } catch {}
  }

  // ============================================================================
  // Governance Queue A: Experience Drafts (Draft -> Verified Memory Defense)
  // ============================================================================
  async function loadDrafts() {
    const box = document.getElementById("sup-drafts-list");
    try {
      const data = await FactoryAPI.request("/api/drafts");
      const items = data.drafts || [];
      const esc = FactoryAPI.escapeHtml;

      if (!items.length) {
        box.innerHTML = `
          <div class="card" style="text-align:center;padding:1.8rem 1.2rem;">
            <div style="font-size:1.8rem;margin-bottom:0.35rem;">🛡️</div>
            <div style="font-weight:900;font-size:0.98rem;">پیش‌نویس تجربه‌ای در صف نیست</div>
            <div class="w-thin" style="font-size:0.83rem;">هر تجربه‌ای که اپراتور از PWA ثبت کند ابتدا اینجا می‌آید تا پس از تایید شما وارد حافظه شود.</div>
          </div>
        `;
        return;
      }

      box.innerHTML = items
        .map((d) => {
          const stTag =
            d.status === "draft"
              ? `<span class="tag tag-pending">⏳ پیش‌نویس (منتظر تایید)</span>`
              : d.status === "verified"
              ? `<span class="tag tag-approved">✅ تایید و منتشرشده (${esc(d.published_kb_id)})</span>`
              : `<span class="tag tag-rejected">❌ ردشده (${esc(d.reviewed_by)})</span>`;

          const symHtml = (d.symptoms || []).map((s) => `<span class="tag tag-locked" style="font-size:0.74rem;">${esc(s)}</span>`).join(" ");
          const stepsHtml = (d.steps || [])
            .map(
              (s, i) =>
                `<li style="font-size:0.85rem;margin-bottom:0.25rem;"><strong>گام ${FactoryAPI.fmtNum(i + 1)}:</strong> ${esc(s.action)} ${s.requires_approval ? '<span class="tag tag-pending" style="font-size:0.7rem;">🔒 حساس</span>' : ""}</li>`
            )
            .join("");

          const actionHtml =
            d.status === "draft"
              ? `
                <div style="margin-top:0.75rem;padding-top:0.7rem;border-top:1px dashed #CBD5E1;">
                  <input id="dnote-${esc(d.id)}" class="input" style="margin-bottom:0.55rem;padding:0.5rem 0.75rem;font-size:0.84rem;"
                         placeholder="یادداشت فنی یا دلیل تایید/رد سرپرست (اختیاری)..." />
                  <div style="display:flex;gap:0.55rem;flex-wrap:wrap;">
                    <button type="button" class="btn btn-primary btn-sm" onclick="SupApp.decideDraft('${esc(d.id)}','verified')">
                      ✅ تایید و انتشار در حافظه زنده (Verified)
                    </button>
                    <button type="button" class="btn btn-danger btn-sm" onclick="SupApp.decideDraft('${esc(d.id)}','rejected')">
                      ❌ رد پیش‌نویس (عدم ورود به حافظه)
                    </button>
                  </div>
                </div>
              `
              : d.review_note
              ? `<div class="w-thin" style="font-size:0.8rem;margin-top:0.45rem;">یادداشت ممیزی: ${esc(d.review_note)}</div>`
              : "";

          return `
            <div class="draft-card ${d.status}">
              <div class="section-head" style="margin-bottom:0.35rem;">
                <div>
                  <span style="font-weight:900;font-size:0.96rem;">${esc(d.title)}</span>
                  <span class="w-thin" style="font-size:0.76rem;margin-right:6px;">(${esc(d.id)})</span>
                </div>
                ${stTag}
              </div>
              <div style="font-size:0.83rem;color:#334155;margin-bottom:0.4rem;">
                <strong>ارسال‌کننده:</strong> ${esc(d.submitted_by)} (${esc(FactoryAPI.ROLE_FA[d.submitted_role] || d.submitted_role)}) ·
                <strong>تجهیز:</strong> ${esc(d.equipment)} ·
                <span class="w-thin">${esc(d.created_at)}</span>
              </div>
              <div style="display:flex;gap:0.35rem;flex-wrap:wrap;margin-bottom:0.5rem;">${symHtml}</div>
              <div style="font-weight:700;font-size:0.82rem;color:#0B1F3A;margin-bottom:0.2rem;">مراحل پیشنهادی برای ثبت در حافظه:</div>
              <ul style="margin:0 1.1rem 0 0;padding:0;">${stepsHtml}</ul>
              ${actionHtml}
            </div>
          `;
        })
        .join("");
    } catch (err) {
      box.innerHTML = `<div class="alert-box alert-err">${FactoryAPI.escapeHtml(err.message)}</div>`;
    }
  }

  async function decideDraft(draftId, decision) {
    const noteEl = document.getElementById(`dnote-${draftId}`);
    const note = noteEl ? noteEl.value.trim() : "";
    try {
      const res = await FactoryAPI.request(`/api/drafts/${encodeURIComponent(draftId)}/decide`, {
        method: "POST",
        body: { decision, supervisor_name: user.name, review_note: note },
      });
      if (decision === "verified") {
        FactoryAPI.toast(`✅ تجربه تایید شد و با کد رسمی ${res.published_kb_id} در حافظه زنده منتشر گردید!`);
      } else {
        FactoryAPI.toast("❌ پیش‌نویس رد شد و وارد حافظه کارخانه نگردید.", "warn");
      }
      loadHealth();
      loadDrafts();
      loadAudit();
      loadKB();
    } catch (err) {
      FactoryAPI.toast(err.message, "err");
    }
  }

  // ============================================================================
  // Governance Queue B: Live Step Unlocks (HITL)
  // ============================================================================
  async function loadApprovals() {
    const box = document.getElementById("sup-approvals-list");
    try {
      const data = await FactoryAPI.request("/api/approvals");
      const items = data.requests || [];
      const esc = FactoryAPI.escapeHtml;

      if (!items.length) {
        box.innerHTML = `
          <div class="card" style="text-align:center;padding:1.8rem 1.2rem;">
            <div style="font-size:1.8rem;margin-bottom:0.35rem;">✅</div>
            <div style="font-weight:900;font-size:0.98rem;">صف تایید قفل مراحل خالی است</div>
            <div class="w-thin" style="font-size:0.83rem;">برای تست زنده، از «PWA اپراتور» درخواست باز کردن قفل گام حساس بفرستید.</div>
          </div>
        `;
        return;
      }

      box.innerHTML = items
        .map((r) => {
          const stTag =
            r.status === "pending"
              ? `<span class="tag tag-pending">⏳ منتظر تایید سرپرست</span>`
              : r.status === "approved"
              ? `<span class="tag tag-approved">🔓 تاییدشده (${esc(r.supervisor_name)})</span>`
              : `<span class="tag tag-rejected">❌ ردشده (${esc(r.supervisor_name)})</span>`;

          const stepsHtml = (r.locked_steps || [])
            .map(
              (s) =>
                `<li style="font-size:0.86rem;margin-bottom:0.25rem;"><strong>[${esc(s.source_id)}]</strong> ${esc(s.action)}</li>`
            )
            .join("");

          const energyHtml = r.energy_impact
            ? `<div class="tag tag-exp" style="margin-top:0.35rem;">⚡ افت راندمان ${r.energy_impact.efficiency_drop_pct}٪ · خسارت ماهانه ${FactoryAPI.fmtNum(r.energy_impact.monthly_loss_toman)} تومان</div>`
            : "";

          const actionHtml =
            r.status === "pending"
              ? `
                <div style="margin-top:0.75rem;padding-top:0.7rem;border-top:1px dashed #CBD5E1;">
                  <input id="note-${esc(r.id)}" class="input" style="margin-bottom:0.55rem;padding:0.5rem 0.75rem;font-size:0.84rem;"
                         placeholder="یادداشت فنی یا دستورالعمل ایمنی سرپرست (اختیاری)..." />
                  <div style="display:flex;gap:0.55rem;flex-wrap:wrap;">
                    <button type="button" class="btn btn-primary btn-sm" onclick="SupApp.decideApproval('${esc(r.id)}','approved')">
                      ✅ تایید و باز کردن قفل در PWA اپراتور
                    </button>
                    <button type="button" class="btn btn-danger btn-sm" onclick="SupApp.decideApproval('${esc(r.id)}','rejected')">
                      ❌ رد درخواست
                    </button>
                  </div>
                </div>
              `
              : r.supervisor_note
              ? `<div class="w-thin" style="font-size:0.8rem;margin-top:0.45rem;">یادداشت سرپرست: ${esc(r.supervisor_note)}</div>`
              : "";

          return `
            <div class="approval-card ${r.status}">
              <div class="section-head" style="margin-bottom:0.4rem;">
                <div>
                  <span style="font-weight:900;font-size:0.96rem;">${esc(r.equipment)}</span>
                  <span class="w-thin" style="font-size:0.78rem;margin-right:6px;">(${esc(r.id)})</span>
                </div>
                ${stTag}
              </div>
              <div style="font-size:0.84rem;color:#334155;margin-bottom:0.35rem;">
                <strong>درخواست‌کننده:</strong> ${esc(r.operator_name)} (${esc(FactoryAPI.ROLE_FA[r.operator_role] || r.operator_role)}) ·
                <span class="w-thin">${esc(r.created_at)}</span>
              </div>
              <div style="font-size:0.85rem;background:#F8FAFC;border-radius:11px;padding:0.5rem 0.7rem;border:1px solid #E2E8F0;margin-bottom:0.45rem;">
                <strong>گزارش:</strong> ${esc(r.query_text)}
              </div>
              <div style="font-weight:700;font-size:0.82rem;color:#0B1F3A;margin-bottom:0.2rem;">گام‌های حساس نیازمند مجوز:</div>
              <ul style="margin:0 1.1rem 0 0;padding:0;">${stepsHtml}</ul>
              ${energyHtml}
              ${actionHtml}
            </div>
          `;
        })
        .join("");
    } catch (err) {
      box.innerHTML = `<div class="alert-box alert-err">${FactoryAPI.escapeHtml(err.message)}</div>`;
    }
  }

  async function decideApproval(reqId, decision) {
    const noteEl = document.getElementById(`note-${reqId}`);
    const note = noteEl ? noteEl.value.trim() : "";
    try {
      await FactoryAPI.request(`/api/approvals/${encodeURIComponent(reqId)}/decide`, {
        method: "POST",
        body: { decision, supervisor_name: user.name, supervisor_note: note },
      });
      FactoryAPI.toast(
        decision === "approved"
          ? "🔓 قفل تایید شد و بلافاصله روی صفحه PWA اپراتور باز شد!"
          : "❌ درخواست رد شد و به اپراتور اطلاع داده شد.",
        decision === "approved" ? "ok" : "warn"
      );
      loadHealth();
      loadApprovals();
      loadAudit();
    } catch (err) {
      FactoryAPI.toast(err.message, "err");
    }
  }

  async function loadAudit() {
    const box = document.getElementById("sup-audit-list");
    try {
      const data = await FactoryAPI.request("/api/audit");
      const logs = data.logs || [];
      if (!logs.length) {
        box.innerHTML = `<div class="w-thin" style="font-size:0.82rem;padding:0.8rem;">هنوز رویدادی ثبت نشده است.</div>`;
        return;
      }
      box.innerHTML = logs
        .map(
          (l) => `
            <div class="audit-row">
              <div>
                <strong style="color:#0B1F3A;">${FactoryAPI.escapeHtml(l.actor_name)}</strong>
                <div style="color:#334155;">${FactoryAPI.escapeHtml(l.details)}</div>
              </div>
              <div class="w-thin" style="font-size:0.74rem;white-space:nowrap;">${FactoryAPI.escapeHtml(l.created_at.slice(11))}</div>
            </div>
          `
        )
        .join("");
    } catch {}
  }

  document.getElementById("sup-refresh-approvals").addEventListener("click", () => {
    loadHealth();
    loadDrafts();
    loadApprovals();
    loadAudit();
  });

  // ============================================================================
  // Operational Intelligence Analytics Dashboard (Custom Precision SVG Charts)
  // ============================================================================
  function renderPdmSvg(pdm) {
    const trend = pdm.trend || [];
    if (!trend.length) return `<div class="w-thin" style="padding:1rem;">داده دمای دودکش کافی نیست.</div>`;

    const w = 540, h = 205, padL = 44, padR = 52, padT = 20, padB = 34;
    const minY = 175;
    const maxY = Math.max(275, pdm.projected_7d_temp_c + 12, ...trend.map((p) => p.flue_temp_c + 12));
    const totalPts = trend.length + 1; // +1 for 7-day projected point
    const stepX = (w - padL - padR) / Math.max(1, totalPts - 1);

    const yPos = (val) => padT + (1 - (val - minY) / (maxY - minY)) * (h - padT - padB);
    const critY = yPos(240);

    const coords = trend.map((p, i) => ({
      x: padL + i * stepX,
      y: yPos(p.flue_temp_c),
      label: p.date,
      temp: p.flue_temp_c,
      isLive: !p.is_seed,
    }));
    const projX = padL + (totalPts - 1) * stepX;
    const projY = yPos(pdm.projected_7d_temp_c);

    const lineD = coords.map((c, i) => `${i === 0 ? "M" : "L"}${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" ");
    const areaD = `${lineD} L${coords[coords.length - 1].x.toFixed(1)},${h - padB} L${coords[0].x.toFixed(1)},${h - padB} Z`;
    const lastC = coords[coords.length - 1];

    const yTicks = [180, 210, 240, 270].filter((v) => v <= maxY);
    const gridHtml = yTicks
      .map(
        (v) => `
          <line x1="${padL}" y1="${yPos(v).toFixed(1)}" x2="${w - padR + 12}" y2="${yPos(v).toFixed(1)}" stroke="#E2E8F0" stroke-width="1"/>
          <text x="${padL - 6}" y="${(yPos(v) + 3.5).toFixed(1)}" text-anchor="end" fill="#64748B" font-size="10">${v}°</text>
        `
      )
      .join("");

    const ptsHtml = coords
      .map(
        (c) => `
          <circle cx="${c.x.toFixed(1)}" cy="${c.y.toFixed(1)}" r="${c.isLive ? 5.5 : 4.2}" fill="${c.temp >= 240 ? "#DC2626" : "#0F766E"}" stroke="#FFFFFF" stroke-width="1.8"/>
          <text x="${c.x.toFixed(1)}" y="${(c.y - 9).toFixed(1)}" text-anchor="middle" fill="#0B1F3A" font-size="9.5" font-weight="700">${c.temp}°</text>
          <text x="${c.x.toFixed(1)}" y="${h - 10}" text-anchor="middle" fill="#64748B" font-size="9.5">${c.label}</text>
        `
      )
      .join("");

    return `
      <svg viewBox="0 0 ${w} ${h}" style="width:100%;height:auto;display:block;">
        <defs>
          <linearGradient id="pdmArea" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="#D97706" stop-opacity="0.28"/>
            <stop offset="100%" stop-color="#0F766E" stop-opacity="0.02"/>
          </linearGradient>
        </defs>
        ${gridHtml}
        <!-- 240C Critical Fouling Threshold -->
        <line x1="${padL}" y1="${critY.toFixed(1)}" x2="${w - padR + 18}" y2="${critY.toFixed(1)}" stroke="#DC2626" stroke-width="1.3" stroke-dasharray="5,4"/>
        <text x="${w - padR + 22}" y="${(critY + 3.5).toFixed(1)}" fill="#DC2626" font-size="9" font-weight="700">آستانه ۲۴۰°</text>

        <path d="${areaD}" fill="url(#pdmArea)"/>
        <path d="${lineD}" fill="none" stroke="#0F766E" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>

        <!-- OLS 7-Day Forecast Dashed Segment -->
        <line x1="${lastC.x.toFixed(1)}" y1="${lastC.y.toFixed(1)}" x2="${projX.toFixed(1)}" y2="${projY.toFixed(1)}" stroke="#D97706" stroke-width="2.4" stroke-dasharray="6,4"/>
        <circle cx="${projX.toFixed(1)}" cy="${projY.toFixed(1)}" r="5.2" fill="#F59E0B" stroke="#FFFFFF" stroke-width="2"/>
        <text x="${projX.toFixed(1)}" y="${(projY - 10).toFixed(1)}" text-anchor="middle" fill="#B45309" font-size="10" font-weight="700">${pdm.projected_7d_temp_c}°</text>
        <text x="${projX.toFixed(1)}" y="${h - 10}" text-anchor="middle" fill="#B45309" font-size="9.5" font-weight="700">+۷ روز</text>

        ${ptsHtml}
      </svg>
    `;
  }

  function renderParetoSvg(pareto) {
    if (!pareto || !pareto.length) return `<div class="w-thin">داده‌ای برای پارتو وجود ندارد.</div>`;
    const items = pareto.slice(0, 5);
    const w = 440, h = 185, padL = 34, padR = 36, padT = 18, padB = 34;
    const maxCnt = Math.max(...items.map((x) => x.incidents), 1);
    const slotW = (w - padL - padR) / items.length;
    const barW = Math.min(46, slotW * 0.54);

    const yBar = (v) => padT + (1 - v / maxCnt) * (h - padT - padB);
    const yPct = (p) => padT + (1 - p / 100) * (h - padT - padB);
    const y80 = yPct(80);

    const bars = items
      .map((it, i) => {
        const cx = padL + i * slotW + slotW / 2;
        const bx = cx - barW / 2;
        const by = yBar(it.incidents);
        const bh = h - padB - by;
        const shortName = it.equipment.split("(")[0].trim().slice(0, 14);
        return `
          <rect x="${bx.toFixed(1)}" y="${by.toFixed(1)}" width="${barW.toFixed(1)}" height="${bh.toFixed(1)}" rx="7" fill="url(#barGrad)"/>
          <text x="${cx.toFixed(1)}" y="${(by - 5).toFixed(1)}" text-anchor="middle" fill="#0B1F3A" font-size="10" font-weight="700">${it.incidents}</text>
          <text x="${cx.toFixed(1)}" y="${h - 10}" text-anchor="middle" fill="#475569" font-size="9">${FactoryAPI.escapeHtml(shortName)}</text>
        `;
      })
      .join("");

    const linePts = items.map((it, i) => ({
      x: padL + i * slotW + slotW / 2,
      y: yPct(it.cumulative_pct),
      pct: it.cumulative_pct,
    }));
    const cumD = linePts.map((p, i) => `${i === 0 ? "M" : "L"}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");
    const dots = linePts
      .map(
        (p) => `
          <circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="4" fill="#F59E0B" stroke="#FFFFFF" stroke-width="1.5"/>
          <text x="${p.x.toFixed(1)}" y="${(p.y - 7).toFixed(1)}" text-anchor="middle" fill="#B45309" font-size="9" font-weight="700">${p.pct}%</text>
        `
      )
      .join("");

    return `
      <svg viewBox="0 0 ${w} ${h}" style="width:100%;height:auto;display:block;">
        <defs>
          <linearGradient id="barGrad" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="#0F766E"/>
            <stop offset="100%" stop-color="#0B1F3A"/>
          </linearGradient>
        </defs>
        <line x1="${padL}" y1="${h - padB}" x2="${w - padR}" y2="${h - padB}" stroke="#CBD5E1" stroke-width="1"/>
        <line x1="${padL}" y1="${y80.toFixed(1)}" x2="${w - padR}" y2="${y80.toFixed(1)}" stroke="#D97706" stroke-width="1.1" stroke-dasharray="4,4"/>
        <text x="${w - padR + 4}" y="${(y80 + 3).toFixed(1)}" fill="#B45309" font-size="9" font-weight="700">80%</text>
        ${bars}
        <path d="${cumD}" fill="none" stroke="#F59E0B" stroke-width="2.3" stroke-linecap="round"/>
        ${dots}
      </svg>
    `;
  }

  async function loadAnalytics() {
    try {
      const data = await FactoryAPI.request("/api/analytics/overview");
      const k = data.kpis;
      const comp = data.data_composition;
      const pdm = data.energy_pdm;
      const esc = FactoryAPI.escapeHtml;

      document.getElementById("an-data-comp").textContent =
        `پایه تحلیل: ${FactoryAPI.fmtNum(comp.total_events)} رخداد (${FactoryAPI.fmtNum(comp.live_events)} زنده + ${FactoryAPI.fmtNum(comp.seed_baseline_events)} سابقه ۱۴ روزه)`;

      // Methodology transparency grid
      document.getElementById("an-methodology-grid").innerHTML = (data.methodology || [])
        .map(
          (m) => `
            <div class="method-card">
              <div style="font-weight:900;color:#0B1F3A;margin-bottom:0.2rem;">${esc(m.module)}</div>
              <div style="color:#334155;margin-bottom:0.2rem;"><strong>داده ورودی:</strong> ${esc(m.source)}</div>
              <div style="color:#0F766E;"><strong>فرمول / منطق:</strong> ${esc(m.formula)}</div>
            </div>
          `
        )
        .join("");

      // Top KPIs
      document.getElementById("an-kpi-mttr").textContent = `${k.avg_mttr_min} دقیقه`;
      document.getElementById("an-kpi-mttr-sub").textContent = `کاهش ${k.mttr_reduction_pct}٪ نسبت به روش دستی (${k.baseline_min} دقیقه)`;
      document.getElementById("an-kpi-saved").textContent = `${k.total_time_saved_hr} ساعت`;
      document.getElementById("an-kpi-saved-sub").textContent = `معادل ${FactoryAPI.fmtNum(k.total_time_saved_min)} دقیقه توقف نجات‌یافته`;
      document.getElementById("an-kpi-cov").textContent = `${k.coverage_pct}٪`;
      document.getElementById("an-kpi-cov-sub").textContent = `از کل ${FactoryAPI.fmtNum(k.total_diagnoses)} رخداد بررسی‌شده`;
      document.getElementById("an-kpi-payback").textContent = pdm.has_data ? `${pdm.payback_days} روز` : "—";
      document.getElementById("an-kpi-payback-sub").textContent = pdm.has_data
        ? `خسارت فعلی بویلر: ${FactoryAPI.fmtNum(pdm.latest_monthly_loss_toman)} ت/ماه`
        : "در انتظار داده بویلر";

      // 1. Energy-Drift PdM
      document.getElementById("an-pdm-slope").textContent = `شیب: +${pdm.drift_c_per_week}°C / هفته`;
      document.getElementById("an-pdm-chart").innerHTML = renderPdmSvg(pdm);
      document.getElementById("an-pdm-recommendation").innerHTML = `
        <div class="pdm-callout ${pdm.level}">
          <strong>💡 توصیه نگهداری پیش‌بینانه اقتصادی:</strong> ${esc(pdm.recommendation)}
        </div>
      `;

      // 2. Pareto 80/20
      document.getElementById("an-pareto-chart").innerHTML = renderParetoSvg(data.pareto);
      document.getElementById("an-pareto-list").innerHTML = (data.pareto || [])
        .map(
          (p) => `
            <div style="display:flex;justify-content:space-between;font-size:0.81rem;padding:0.28rem 0;border-bottom:1px dashed #E2E8F0;">
              <span><strong>${esc(p.equipment)}</strong></span>
              <span class="w-thin">${FactoryAPI.fmtNum(p.incidents)} رخداد (${p.share_pct}٪ · تجمعی ${p.cumulative_pct}٪)</span>
            </div>
          `
        )
        .join("");

      // 3. Shift Pattern Analysis
      const peak = data.shifts.peak_shift;
      document.getElementById("an-peak-shift-tag").textContent = peak
        ? `اوج خطا: شیفت ${peak.shift} (${peak.share_pct}٪)`
        : "—";
      document.getElementById("an-shift-tiles").innerHTML = (data.shifts.breakdown || [])
        .map(
          (sh) => `
            <div class="shift-tile ${peak && sh.shift === peak.shift && sh.count > 0 ? "peak" : ""}">
              <div style="font-weight:900;font-size:0.95rem;color:#0B1F3A;">شیفت ${esc(sh.shift)}</div>
              <div class="w-thin" style="font-size:0.74rem;margin-bottom:0.25rem;">ساعت ${esc(sh.hours)}</div>
              <div style="font-weight:900;font-size:1.35rem;color:#0F766E;">${FactoryAPI.fmtNum(sh.count)}</div>
              <div style="font-size:0.76rem;color:#475569;">${sh.share_pct}٪ · MTTR: ${sh.avg_mttr_min} دق</div>
            </div>
          `
        )
        .join("");

      // 4. Living SOP Alerts
      const alerts = data.living_sop_alerts || [];
      document.getElementById("an-living-sop-list").innerHTML = alerts.length
        ? alerts
            .map(
              (a) => `
                <div class="sop-rev-card">
                  <div style="display:flex;justify-content:space-between;gap:0.4rem;flex-wrap:wrap;margin-bottom:0.25rem;">
                    <span class="tag tag-sop">${esc(a.exp_id)} ← ${esc(a.paired_sop_id)}</span>
                    <span class="tag tag-approved">${FactoryAPI.fmtNum(a.citations)} بار استناد</span>
                  </div>
                  <div style="font-size:0.83rem;color:#0B1F3A;line-height:1.65;">${esc(a.suggestion)}</div>
                </div>
              `
            )
            .join("")
        : `<div class="w-thin" style="font-size:0.82rem;">تا این لحظه تجربه‌ای به آستانه ۳ بار استناد برای بازنگری SOP نرسیده است.</div>`;

      // 5. Expert Impact Leaderboard
      const rankCls = ["gold", "silver", "bronze"];
      document.getElementById("an-expert-list").innerHTML = (data.expert_leaderboard || [])
        .map(
          (ex, i) => `
            <div class="expert-row">
              <div style="display:flex;align-items:center;gap:0.65rem;">
                <span class="expert-rank ${rankCls[i] || ""}">${FactoryAPI.fmtNum(i + 1)}</span>
                <div>
                  <div style="font-weight:900;font-size:0.9rem;color:#0B1F3A;">${esc(ex.name)}</div>
                  <div class="w-thin" style="font-size:0.76rem;">
                    ${FactoryAPI.fmtNum(ex.docs_count)} سند · ${FactoryAPI.fmtNum(ex.citations_count)} استناد واقعی · ${FactoryAPI.fmtNum(ex.saved_min)} دقیقه توقف نجات‌یافته
                  </div>
                </div>
              </div>
              <div style="text-align:left;">
                <div style="font-weight:900;font-size:1.05rem;color:#0F766E;">${FactoryAPI.fmtNum(ex.score)}</div>
                <div class="w-thin" style="font-size:0.7rem;">امتیاز اثرگذاری</div>
              </div>
            </div>
          `
        )
        .join("");
    } catch (err) {
      FactoryAPI.toast(err.message, "err");
    }
  }

  document.getElementById("an-refresh-btn").addEventListener("click", () => {
    loadAnalytics();
    FactoryAPI.toast("📈 داشبورد هوش عملیاتی با آخرین داده‌ها بروزرسانی شد.");
  });

  document.getElementById("btn-copy-pbi-url").addEventListener("click", async () => {
    const feedUrl = `${window.location.origin}/api/analytics/powerbi-feed`;
    try {
      await navigator.clipboard.writeText(feedUrl);
      FactoryAPI.toast(`🔗 لینک زنده Power BI کپی شد: ${feedUrl}`);
    } catch {
      FactoryAPI.toast(`لینک زنده Power BI: ${feedUrl}`);
    }
  });

  // ============================================================================
  // Supervisor 3D Demo Cards + Voice + Diagnosis
  // ============================================================================
  const supQueryEl = document.getElementById("sup-query");
  document.querySelectorAll("#sup-demo-grid .bento-card").forEach((card) => {
    card.addEventListener("click", () => {
      document.querySelectorAll("#sup-demo-grid .bento-card").forEach((c) => c.classList.remove("active"));
      card.classList.add("active");
      supQueryEl.value = DEMO_QUERIES[card.dataset.demo] || "";
      FactoryAPI.toast("سناریوی تجهیز انتخاب شد.");
    });
  });

  VoiceWidget.mount({
    containerId: "sup-voice-diag-mount",
    title: "گزارش صوتی فارسی",
    subtitle: "با دکمه «شروع ضبط» صحبت کنید و پس از پایان «قطع ویس» را بزنید",
    onTranscript: async (text) => {
      supQueryEl.value = text;
    },
  });

  VoiceWidget.mount({
    containerId: "sup-voice-exp-mount",
    title: "ثبت صوتی تجربه فنی (پر کردن خودکار فرم)",
    subtitle: "شرح مشکل و راه‌حل موفق را بگویید تا عنوان، علائم و گام‌ها خودکار پر شوند",
    onTranscript: async (text) => {
      const wrap = document.getElementById("sup-voice-raw-wrap");
      const rawBox = document.getElementById("sup-voice-raw-text");
      wrap.classList.remove("hidden");
      rawBox.innerHTML = `<strong>🎙️ متن شنیده‌شده:</strong> ${FactoryAPI.escapeHtml(text)}<br/><span style="color:#0F766E;">⏳ در حال استخراج ساختاریافته فیلدها...</span>`;
      try {
        const res = await FactoryAPI.request("/api/kb/parse-experience", {
          method: "POST",
          body: { raw_text: text },
        });
        const p = res.parsed;
        document.getElementById("sup-exp-eq").value = p.equipment || "تجهیز صنعتی";
        document.getElementById("sup-exp-title").value = p.title || "";
        document.getElementById("sup-exp-sym").value = p.symptoms || "";
        document.getElementById("sup-exp-s1").value = p.step1 || text;
        document.getElementById("sup-exp-s2").value = p.step2 || "";
        document.getElementById("sup-exp-lock").checked = !!p.step2_requires_approval;
        rawBox.innerHTML = `<strong>🎙️ متن شنیده‌شده:</strong> ${FactoryAPI.escapeHtml(text)}<br/><strong>✅ فیلدها خودکار پر شدند (${FactoryAPI.escapeHtml(p.engine_mode)}) — بررسی و ذخیره کنید.</strong>`;
        FactoryAPI.toast("🧠 فرم تجربه از روی صدای شما خودکار تکمیل شد!");
      } catch {
        document.getElementById("sup-exp-s1").value = text;
      }
    },
  });

  const supAnalyzeBtn = document.getElementById("sup-analyze-btn");
  const supResultsEl = document.getElementById("sup-results-section");

  supAnalyzeBtn.addEventListener("click", async () => {
    const q = supQueryEl.value.trim();
    if (!q) return FactoryAPI.toast("شرح خرابی را وارد کنید.", "warn");
    supAnalyzeBtn.disabled = true;
    supAnalyzeBtn.textContent = "⏳ در حال تحلیل...";
    try {
      const data = await FactoryAPI.request("/api/diagnose", {
        method: "POST",
        body: { query: q, user_role: "supervisor", user_name: user.name },
      });
      activePlan = data.plan;
      liveEnergy = activePlan.energy_impact;
      await renderSupResults(true);
      FactoryAPI.toast("✅ تحلیل مستند تکمیل شد و در داشبورد «هوش عملیاتی» نیز ثبت گردید.");
      FactoryAPI.smoothScrollTo("sup-results-section", "start");
    } catch (err) {
      FactoryAPI.toast(err.message, "err");
    } finally {
      supAnalyzeBtn.disabled = false;
      supAnalyzeBtn.textContent = "🔍 تحلیل مستند (دسترسی کامل سرپرست)";
    }
  });

  async function renderSupResults(showBanner = false) {
    if (!activePlan) return;
    supResultsEl.classList.remove("hidden");
    const p = activePlan;
    const esc = FactoryAPI.escapeHtml;

    let html = "";
    if (showBanner) {
      html += `
        <div class="results-ready-bar">
          <span>✅ تحلیل مستند سرپرست تکمیل شد</span>
          <span style="font-size:0.8rem;">${esc(p.engine_mode)}</span>
        </div>
      `;
    }
    if (!p.found_solution) {
      html += `<div class="alert-box alert-err">⛔ ${esc(p.probable_cause)}</div>`;
      supResultsEl.innerHTML = html;
      return;
    }

    html += `
      <div class="kpi-grid">
        <div class="kpi-card"><div class="kpi-label">اسناد استنادشده</div><div class="kpi-val">${FactoryAPI.fmtNum(p.citations.length)} سند</div></div>
        <div class="kpi-card"><div class="kpi-label">تخمین زمان رفع</div><div class="kpi-val">~${FactoryAPI.fmtNum(p.estimated_resolution_min)} دقیقه</div></div>
        <div class="kpi-card"><div class="kpi-label">صرفه‌جویی MTTR</div><div class="kpi-val">~${FactoryAPI.fmtNum(p.estimated_time_saved_min)} دقیقه</div></div>
        <div class="kpi-card"><div class="kpi-label">تجهیز هدف</div><div class="kpi-val" style="font-size:1.05rem;">${esc(p.equipment)}</div></div>
      </div>

      <div class="diagnosis-box">
        <div style="font-weight:700;font-size:0.84rem;color:#0F766E;margin-bottom:0.25rem;">📌 تشخیص مستند (${esc(p.engine_mode)})</div>
        <div style="font-size:0.96rem;">${esc(p.probable_cause)}</div>
      </div>
    `;

    if (liveEnergy) {
      html += `
        <div class="card" style="margin-bottom:1rem;">
          <h3 style="font-weight:900;font-size:1.05rem;margin-bottom:0.65rem;">⚡ شبیه‌ساز زنده مهندسی انرژی دیگ بخار</h3>
          <div class="two-col-even" style="margin-bottom:0.75rem;">
            <div>
              <label class="field-label">دمای دودکش: <span id="lbl-temp">${liveEnergy.flue_temp_c || 250}</span>°C</label>
              <input id="sl-temp" type="range" min="180" max="360" step="5" value="${liveEnergy.flue_temp_c || 250}" style="width:100%;accent-color:#0F766E;" />
            </div>
            <div>
              <label class="field-label">ظرفیت بویلر: <span id="lbl-cap">${liveEnergy.boiler_capacity_ton_hr || 5}</span> تن/ساعت</label>
              <input id="sl-cap" type="range" min="1" max="25" step="1" value="${liveEnergy.boiler_capacity_ton_hr || 5}" style="width:100%;accent-color:#0F766E;" />
            </div>
          </div>
          <div id="sup-energy-live-box"></div>
        </div>
      `;
    }

    html += `<div class="bento-grid-2" style="margin-bottom:1rem;">`;
    p.citations.forEach((c) => {
      const isSop = c.type === "SOP رسمی";
      html += `
        <div class="cite-card ${isSop ? "sop" : "exp"}">
          <span class="tag ${isSop ? "tag-sop" : "tag-exp"}">${isSop ? "📘" : "🛠️"} ${esc(c.id)} — ${esc(c.type)}</span>
          <div style="font-weight:700;margin:0.35rem 0 0.2rem;">${esc(c.title)}</div>
          <div class="w-thin" style="font-size:0.8rem;">تاییدکننده: ${esc(c.verified_by)}</div>
        </div>
      `;
    });
    html += `</div>`;

    html += `<div class="card">`;
    html += `<div class="section-head"><h3 style="font-weight:900;font-size:1rem;">✅ چک‌لیست کامل اجرایی و صدور دستورکار</h3>
             <button id="sup-wo-btn" type="button" class="btn btn-primary btn-sm">📥 صدور و دانلود دستورکار (.txt)</button></div>`;
    p.authorized_steps.forEach((s) => {
      html += `
        <label class="check-item ${s.requires_approval ? "unlocked" : ""}">
          <input type="checkbox" />
          <div>
            <strong>گام ${FactoryAPI.fmtNum(s.step_number)} (${esc(s.source_id)})</strong>
            ${s.requires_approval ? '<span class="tag tag-approved" style="margin-right:6px;">🔓 مجاز با سطح سرپرست</span>' : ""}
            <div style="font-size:0.88rem;margin-top:0.15rem;">${esc(s.action)}</div>
          </div>
        </label>
      `;
    });
    html += `</div>`;

    supResultsEl.innerHTML = html;

    if (liveEnergy) {
      const slT = document.getElementById("sl-temp");
      const slC = document.getElementById("sl-cap");
      const updateEnergy = async () => {
        document.getElementById("lbl-temp").textContent = slT.value;
        document.getElementById("lbl-cap").textContent = slC.value;
        const res = await FactoryAPI.request("/api/energy/boiler", {
          method: "POST",
          body: { flue_temp_c: Number(slT.value), boiler_capacity_ton_hr: Number(slC.value) },
        });
        liveEnergy = res.impact;
        const e = res.impact;
        const cls = e.efficiency_drop_pct >= 3 ? "critical" : e.efficiency_drop_pct >= 1.5 ? "urgent" : "normal";
        document.getElementById("sup-energy-live-box").innerHTML = `
          <div class="energy-banner ${cls}">🚨 اولویت خودکار: ${esc(e.priority)}</div>
          <div class="kpi-grid">
            <div class="kpi-card"><div class="kpi-label">افت راندمان</div><div class="kpi-val">${e.efficiency_drop_pct}٪</div></div>
            <div class="kpi-card"><div class="kpi-label">راندمان فعلی</div><div class="kpi-val">${e.current_efficiency_pct}٪</div></div>
            <div class="kpi-card"><div class="kpi-label">اتلاف گاز</div><div class="kpi-val">${e.wasted_gas_m3_day} m³/روز</div></div>
            <div class="kpi-card"><div class="kpi-label">خسارت ماهانه</div><div class="kpi-val" style="font-size:1.15rem;">${FactoryAPI.fmtNum(e.monthly_loss_toman)} ت</div></div>
          </div>
          <div class="w-thin" style="font-size:0.8rem;margin-bottom:0.35rem;">📈 منحنی رشد خسارت ماهانه سوخت (میلیون تومان) بر حسب دمای دودکش:</div>
          ${FactoryAPI.renderBoilerCurveSvg(res.curve)}
        `;
      };
      slT.addEventListener("input", updateEnergy);
      slC.addEventListener("input", updateEnergy);
      await updateEnergy();
    }

    document.getElementById("sup-wo-btn").addEventListener("click", async () => {
      const planCopy = { ...activePlan, approval_completed: true };
      const res = await FactoryAPI.request("/api/work-orders", {
        method: "POST",
        body: { operator_name: user.name, plan: planCopy, energy_impact: liveEnergy },
      });
      FactoryAPI.downloadTextFile(`${res.work_order.id}.txt`, res.work_order.content);
      FactoryAPI.toast(`📋 دستورکار ${res.work_order.id} دانلود شد.`);
    });
  }

  // ============================================================================
  // Knowledge Base Browser & Capture (Direct Verified or Draft)
  // ============================================================================
  async function loadKB() {
    const q = document.getElementById("kb-search").value.trim();
    const t = document.getElementById("kb-filter-type").value;
    const box = document.getElementById("sup-kb-list");
    try {
      const data = await FactoryAPI.request(`/api/kb?role=supervisor&doc_type=${encodeURIComponent(t)}&q=${encodeURIComponent(q)}`);
      const esc = FactoryAPI.escapeHtml;
      if (!data.docs.length) {
        box.innerHTML = `<div class="card w-thin">هیچ سندی یافت نشد.</div>`;
        return;
      }
      box.innerHTML = data.docs
        .map((d) => {
          const isSop = d.type === "official_sop";
          const roles = (d.allowed_roles || []).map((r) => FactoryAPI.ROLE_FA[r] || r).join("، ");
          const steps = (d.steps || [])
            .map(
              (s) =>
                `<li style="font-size:0.85rem;margin-bottom:0.25rem;"><strong>گام ${s.step}:</strong> ${esc(s.action)} ${s.requires_approval ? '<span class="tag tag-pending">🔒 حساس</span>' : ""}</li>`
            )
            .join("");
          return `
            <details class="kb-item">
              <summary>
                <span>
                  <span class="tag ${isSop ? "tag-sop" : "tag-exp"}" style="margin-left:6px;">${esc(d.id)}</span>
                  ${esc(d.title)}
                </span>
                <span class="w-thin" style="font-size:0.76rem;">${esc(d.equipment)}</span>
              </summary>
              <div style="margin-top:0.7rem;padding-top:0.65rem;border-top:1px solid #E2E8F0;font-size:0.84rem;">
                <div><strong>تاییدکننده:</strong> ${esc(d.verified_by)} · <strong>دسترسی مجاز:</strong> ${esc(roles)}</div>
                <div style="margin:0.35rem 0;"><strong>علائم:</strong> ${esc((d.symptoms || []).join(" · "))}</div>
                <ul style="margin:0.35rem 1.1rem 0 0;padding:0;">${steps}</ul>
              </div>
            </details>
          `;
        })
        .join("");
    } catch {}
  }

  document.getElementById("kb-search").addEventListener("input", loadKB);
  document.getElementById("kb-filter-type").addEventListener("change", loadKB);

  document.getElementById("sup-fill-exp").addEventListener("click", () => {
    document.getElementById("sup-exp-title").value = "تجربه رفع نوسان فشار بخار بویلر ۲ به دلیل گیرپاژ تله بخار کلکتور اصلی";
    document.getElementById("sup-exp-sym").value = "نوسان فشار بخار، ضربه قوچ در لوله بخار، صدای تقه از کلکتور";
    document.getElementById("sup-exp-s1").value = "بازرسی دمای ورودی و خروجی تله‌های بخار با ترمومتر لیزری و شناسایی تله مسدودشده.";
    document.getElementById("sup-exp-s2").value = "ایزوله‌سازی خط فرعی، شست‌وشوی صافی قبل از تله بخار و بازگشت تدریجی به سرویس.";
  });

  document.getElementById("sup-save-exp").addEventListener("click", async () => {
    const title = document.getElementById("sup-exp-title").value.trim();
    const symRaw = document.getElementById("sup-exp-sym").value.trim();
    const s1 = document.getElementById("sup-exp-s1").value.trim();
    const s2 = document.getElementById("sup-exp-s2").value.trim();
    if (!title || !symRaw || !s1) return FactoryAPI.toast("عنوان، علائم و گام ۱ الزامی هستند.", "warn");
    const steps = [{ action: s1, requires_approval: false }];
    if (s2) steps.push({ action: s2, requires_approval: document.getElementById("sup-exp-lock").checked });
    const direct = document.getElementById("sup-exp-direct").checked;

    const res = await FactoryAPI.request("/api/kb/experience", {
      method: "POST",
      body: {
        equipment: document.getElementById("sup-exp-eq").value.trim(),
        title,
        symptoms: symRaw.replaceAll("،", ",").split(",").map((x) => x.trim()).filter(Boolean),
        steps,
        verified_by: `${user.name} (تایید سرپرست فنی)`,
        avg_resolution_min: 12,
        allowed_roles: ["operator", "technician", "supervisor"],
        actor_name: user.name,
        actor_role: "supervisor",
        publish_directly: direct,
      },
    });
    if (res.status === "verified") {
      document.getElementById("sup-exp-feedback").innerHTML = `<div class="alert-box alert-ok">✅ تجربه تاییدشده <strong>${FactoryAPI.escapeHtml(res.id)}</strong> مستقیم در حافظه زنده منتشر شد!</div>`;
      FactoryAPI.toast(`🧠 تجربه ${res.id} منتشر شد.`);
    } else {
      document.getElementById("sup-exp-feedback").innerHTML = `<div class="alert-box alert-warn">⏳ پیش‌نویس <strong>${FactoryAPI.escapeHtml(res.id)}</strong> در صف تایید تجربیات ثبت شد.</div>`;
      FactoryAPI.toast(`🛡️ پیش‌نویس ${res.id} ثبت شد.`, "warn");
    }
    loadKB();
    loadHealth();
  });

  // ============================================================================
  // Weekly & Monthly Executive Reports Preview & Export Links
  // ============================================================================
  async function loadReportPreview(period) {
    currentReportPeriod = period;
    document.querySelectorAll("#rep-period-tabs button").forEach((b) => {
      b.classList.toggle("btn-primary", b.dataset.period === period);
    });
    document.getElementById("btn-dl-pdf").href = `/api/reports/export?period=${encodeURIComponent(period)}&fmt=pdf`;
    document.getElementById("btn-dl-xlsx").href = `/api/reports/export?period=${encodeURIComponent(period)}&fmt=xlsx`;
    document.getElementById("btn-open-print").href = `/api/reports/print?period=${encodeURIComponent(period)}`;

    try {
      const r = await FactoryAPI.request(`/api/reports/summary?period=${encodeURIComponent(period)}`);
      const s = r.summary;
      document.getElementById("rep-date-range").textContent = `بازه: ${r.date_range}`;
      document.getElementById("rep-kpi-diag").textContent = `${FactoryAPI.fmtNum(s.diagnosis_runs)} مورد`;
      document.getElementById("rep-kpi-apr").textContent = `${FactoryAPI.fmtNum(s.approvals_approved)} / ${FactoryAPI.fmtNum(s.approvals_total)}`;
      document.getElementById("rep-kpi-wo").textContent = `${FactoryAPI.fmtNum(s.work_orders_total)} فرم`;
      document.getElementById("rep-kpi-loss").textContent = `${FactoryAPI.fmtNum(s.total_monthly_energy_loss_toman)} ت`;
      document.getElementById("rep-kb-note").textContent = `مجموع پایگاه دانش: ${FactoryAPI.fmtNum(s.kb_total)} سند (${FactoryAPI.fmtNum(s.sop_count)} SOP + ${FactoryAPI.fmtNum(s.exp_count)} تجربه)`;

      const list = r.equipment_breakdown || [];
      const maxVal = Math.max(...list.map((x) => x[1]), 1);
      const esc = FactoryAPI.escapeHtml;
      document.getElementById("rep-equip-preview").innerHTML = list.length
        ? list
            .map(([eq, cnt]) => {
              const pct = Math.max(10, Math.round((cnt / maxVal) * 100));
              return `
                <div style="margin-bottom:0.65rem;">
                  <div style="display:flex;justify-content:space-between;font-size:0.86rem;margin-bottom:0.2rem;">
                    <strong>${esc(eq)}</strong>
                    <span class="w-thin">${FactoryAPI.fmtNum(cnt)} پرونده / سند</span>
                  </div>
                  <div style="height:10px;background:#E2E8F0;border-radius:999px;overflow:hidden;">
                    <div style="height:100%;width:${pct}%;background:linear-gradient(90deg,#0B1F3A,#0F766E);border-radius:999px;"></div>
                  </div>
                </div>
              `;
            })
            .join("")
        : `<div class="w-thin" style="font-size:0.84rem;">هنوز پرونده‌ای در این بازه ثبت نشده است.</div>`;
    } catch (err) {
      FactoryAPI.toast(err.message, "err");
    }
  }

  document.querySelectorAll("#rep-period-tabs button").forEach((b) => {
    b.addEventListener("click", () => loadReportPreview(b.dataset.period));
  });

  // ============================================================================
  // On-Premise AI Settings & Engine Priority Chain
  // ============================================================================
  async function loadSettings() {
    try {
      const data = await FactoryAPI.request("/api/settings");
      document.getElementById("set-ollama-url").value = data.settings.ollama_url || "http://localhost:11434";
      document.getElementById("set-ollama-model").value = data.settings.ollama_model || "qwen2.5:7b";
      document.getElementById("set-baseline").value = data.settings.baseline_manual_min || 45;
      document.getElementById("set-groq-key").placeholder = data.settings.has_groq_key
        ? "✅ کلید در .env ذخیره و فعال است (برای تغییر وارد کنید)"
        : "کلید رایگان gsk_... را اینجا یا در فایل .env وارد کنید";
      document.getElementById("set-gemini-key").placeholder = data.settings.has_gemini_key
        ? "✅ کلید ذخیره و فعال است (برای تغییر وارد کنید)"
        : "کلید پشتیبان Gemini...";

      const esc = FactoryAPI.escapeHtml;
      const activeTier = data.engine.active_tier;
      document.getElementById("sup-engine-chain").innerHTML = data.engine.chain
        .map((c) => {
          const isActive = c.id === activeTier;
          return `
            <div class="chain-card ${isActive ? "active" : ""}">
              <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:0.25rem;">
                <span class="tag ${isActive ? "tag-approved" : c.ready ? "tag-sop" : "tag-locked"}">اولویت ${FactoryAPI.fmtNum(c.priority)}</span>
                <span style="font-size:0.75rem;font-weight:700;color:${isActive ? "#0F766E" : "#64748B"};">${isActive ? "فعال الان ✓" : c.ready ? "آماده" : "غیرفعال"}</span>
              </div>
              <div style="font-weight:900;font-size:0.9rem;margin-bottom:0.15rem;">${esc(c.name)}</div>
              <div class="w-thin" style="font-size:0.76rem;">${esc(c.detail)}</div>
            </div>
          `;
        })
        .join("");
    } catch {}
  }

  document.getElementById("save-settings-btn").addEventListener("click", async () => {
    const body = {
      ollama_url: document.getElementById("set-ollama-url").value.trim(),
      ollama_model: document.getElementById("set-ollama-model").value.trim(),
      baseline_manual_min: Number(document.getElementById("set-baseline").value || 45),
    };
    const gk = document.getElementById("set-groq-key").value.trim();
    const mk = document.getElementById("set-gemini-key").value.trim();
    if (gk) body.groq_api_key = gk;
    if (mk) body.gemini_api_key = mk;

    const res = await FactoryAPI.request("/api/settings", { method: "POST", body });
    document.getElementById("set-groq-key").value = "";
    document.getElementById("set-gemini-key").value = "";
    FactoryAPI.toast(`⚙️ تنظیمات در .env ذخیره شد · موتور فعال: ${res.engine.active_label}`);
    loadSettings();
    loadHealth();
  });

  document.getElementById("sup-prof-save").addEventListener("click", () => {
    const name = document.getElementById("sup-prof-name").value.trim();
    if (!name) return FactoryAPI.toast("نام سرپرست خالی است.", "warn");
    user.name = name;
    user.unit = document.getElementById("sup-prof-unit").value.trim();
    FactoryAPI.saveUser(user);
    syncHeaderUser();
    FactoryAPI.toast("✅ نام سرپرست ذخیره شد.");
  });

  // ============================================================================
  // Real-Time SSE Events (Live Approvals + Live Drafts + Live Analytics Refresh)
  // ============================================================================
  FactoryAPI.connectEvents({
    approval_created: (req) => {
      FactoryAPI.toast(`🚨 درخواست قفل حساس جدید از ${req.operator_name} برای «${req.equipment}»!`, "warn");
      loadHealth();
      loadApprovals();
      loadAudit();
    },
    approval_decided: () => {
      loadHealth();
      loadApprovals();
      loadAudit();
    },
    draft_created: (drf) => {
      FactoryAPI.toast(`🧠 پیش‌نویس تجربه جدید (${drf.id}) از ${drf.submitted_by} برای تایید رسید!`, "warn");
      loadHealth();
      loadDrafts();
      loadAudit();
    },
    draft_decided: () => {
      loadHealth();
      loadDrafts();
      loadAudit();
      loadKB();
    },
    diagnosis_recorded: () => {
      if (!document.getElementById("view-sup-analytics").classList.contains("hidden")) {
        loadAnalytics();
      }
    },
    kb_updated: () => {
      loadHealth();
      loadKB();
    },
  });

  // ============================================================================
  // Updated Floating Detached Guided Tour (7 Steps Covering All v3 Features)
  // ============================================================================
  const SUP_TOUR_KEY = "fm_sup_tour_dismissed_v3";
  const SUP_TOUR_STEPS = [
    {
      view: "home",
      selector: "#sup-hero-title",
      title: "نمای کلان صنعتی کارخانه",
      body: "وضعیت لحظه‌ای تجهیزات، شمارنده صف‌های تایید و موتور فعال On-Premise را اینجا می‌بینید.",
    },
    {
      view: "approvals",
      selector: "#subtab-drafts",
      title: "صف تایید تجربیات (Draft → Verified)",
      body: "تجربیات ثبت‌شده توسط اپراتورها ابتدا به‌صورت پیش‌نویس اینجا می‌آیند تا با تایید شما وارد حافظه زنده شوند و از مسمومیت حافظه جلوگیری گردد.",
    },
    {
      view: "approvals",
      selector: "#subtab-steps",
      title: "صف تایید قفل مراحل حساس (HITL)",
      body: "وقتی اپراتور از PWA درخواست باز کردن قفل گام حساس بفرستد، اینجا لحظه‌ای نمایش داده می‌شود.",
    },
    {
      view: "analytics",
      selector: "#an-pdm-card",
      title: "تحلیل هوشمند و نگهداری پیش‌بینانه (PdM)",
      body: "این داشبورد با رگرسیون خطی روند دمای دودکش بویلر، پارتو ۸۰/۲۰، الگوی شیفت‌ها، Living SOP و امتیاز استادکاران را زنده تحلیل می‌کند.",
    },
    {
      view: "analytics",
      selector: "#an-pbi-card",
      title: "خروجی و اتصال زنده Microsoft Power BI",
      body: "از اینجا می‌توانید فایل Star-Schema اکسل یا اسکریپت Power Query برای اتصال زنده Power BI Desktop دانلود کنید.",
    },
    {
      view: "reports",
      selector: "#rep-period-tabs",
      title: "گزارش رسمی هفتگی و ماهانه",
      body: "بازه هفتگی یا ماهانه را انتخاب کنید و گزارش رسمی PDF (با فونت کلمه) یا Excel چندشیته بگیرید.",
    },
    {
      view: "settings",
      selector: "#sup-engine-chain",
      title: "اولویت ۴گانه AI و ذخیره در .env",
      body: "سیستم خودکار بین Ollama محلی، Groq، Gemini و موتور مقید آفلاین سوییچ می‌کند.",
    },
  ];

  function startSupervisorTour() {
    FloatingTour.start({
      storageKey: SUP_TOUR_KEY,
      steps: SUP_TOUR_STEPS,
      onSwitchView: (v, sc) => switchView(v, sc),
    });
  }

  const supWelcomeModal = document.getElementById("sup-welcome-modal");
  document.getElementById("sup-welcome-start").addEventListener("click", () => {
    supWelcomeModal.classList.add("hidden");
    sessionStorage.setItem("fm_welcome_shown", "1");
    if (!FloatingTour.isDismissed(SUP_TOUR_KEY)) startSupervisorTour();
  });
  document.getElementById("sup-welcome-skip").addEventListener("click", () => {
    supWelcomeModal.classList.add("hidden");
    sessionStorage.setItem("fm_welcome_shown", "1");
    FloatingTour.stop(true);
    localStorage.setItem(SUP_TOUR_KEY, "1");
  });
  document.getElementById("sup-replay-tour").addEventListener("click", () => {
    FloatingTour.reset(SUP_TOUR_KEY);
    sessionStorage.removeItem("fm_welcome_shown");
    switchView("home", true);
    supWelcomeModal.classList.remove("hidden");
  });

  syncHeaderUser();
  loadHealth();
  if (!sessionStorage.getItem("fm_welcome_shown")) {
    supWelcomeModal.classList.remove("hidden");
  }

  return { switchView, decideApproval, decideDraft };
})();
