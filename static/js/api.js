window.FactoryAPI = (() => {
  const ROLE_FA = {
    operator: "اپراتور خط",
    technician: "تکنسین نت",
    supervisor: "سرپرست فنی",
  };

  function getUser() {
    try {
      const raw = localStorage.getItem("fm_user");
      if (raw) return JSON.parse(raw);
    } catch {}
    return {
      name: "علی محمدی",
      role: "operator",
      unit: "واحد تأسیسات و مهندسی انرژی",
    };
  }

  function saveUser(user) {
    localStorage.setItem("fm_user", JSON.stringify(user));
  }

  function escapeHtml(str) {
    if (str === null || str === undefined) return "";
    return String(str)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  function fmtNum(n) {
    try {
      return Number(n || 0).toLocaleString("fa-IR");
    } catch {
      return String(n);
    }
  }

  async function request(path, options = {}) {
    const opts = { ...options };
    if (opts.body && !(opts.body instanceof FormData)) {
      opts.headers = { "Content-Type": "application/json", ...(opts.headers || {}) };
      opts.body = JSON.stringify(opts.body);
    }
    const resp = await fetch(path, opts);
    if (!resp.ok) {
      let detail = `خطای سرور (${resp.status})`;
      try {
        const j = await resp.json();
        if (j.detail) detail = j.detail;
      } catch {}
      throw new Error(detail);
    }
    return resp.json();
  }

  function toast(message, type = "ok") {
    let box = document.getElementById("toast-container");
    if (!box) {
      box = document.createElement("div");
      box.id = "toast-container";
      document.body.appendChild(box);
    }
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.textContent = message;
    box.appendChild(el);
    setTimeout(() => {
      el.style.opacity = "0";
      el.style.transform = "translateY(8px)";
      setTimeout(() => el.remove(), 240);
    }, 3800);
  }

  function smoothScrollTo(elOrId, block = "start") {
    const el = typeof elOrId === "string" ? document.getElementById(elOrId) : elOrId;
    if (!el) return;
    setTimeout(() => {
      el.scrollIntoView({ behavior: "smooth", block, inline: "nearest" });
    }, 60);
  }

  function connectEvents(handlers = {}) {
    let es = null;
    let closed = false;

    function open() {
      if (closed) return;
      es = new EventSource("/api/events");
      Object.entries(handlers).forEach(([evt, fn]) => {
        es.addEventListener(evt, (e) => {
          try {
            fn(JSON.parse(e.data));
          } catch {}
        });
      });
      es.onerror = () => {
        if (es) es.close();
        if (!closed) setTimeout(open, 2500);
      };
    }

    open();
    return () => {
      closed = true;
      if (es) es.close();
    };
  }

  function downloadTextFile(filename, text) {
    const blob = new Blob([text], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  function renderBoilerCurveSvg(curve) {
    if (!curve || !curve.length) return "";
    const w = 540, h = 165, padL = 42, padR = 16, padT = 16, padB = 28;
    const maxY = Math.max(...curve.map((c) => c.monthly_loss_million), 1);
    const stepX = (w - padL - padR) / Math.max(curve.length - 1, 1);

    const pts = curve.map((c, i) => {
      const x = padL + i * stepX;
      const y = padT + (1 - c.monthly_loss_million / maxY) * (h - padT - padB);
      return { x, y, ...c };
    });

    const lineD = pts.map((p, i) => `${i === 0 ? "M" : "L"}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");
    const areaD = `${lineD} L${pts[pts.length - 1].x.toFixed(1)},${h - padB} L${pts[0].x.toFixed(1)},${h - padB} Z`;

    const labels = pts
      .map(
        (p) =>
          `<text x="${p.x.toFixed(1)}" y="${h - 8}" text-anchor="middle" fill="#64748B" font-size="10">${p.temp_c}°</text>`
      )
      .join("");
    const dots = pts
      .map(
        (p) =>
          `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="3.6" fill="#0F766E" stroke="#FFFFFF" stroke-width="1.5"/>`
      )
      .join("");

    return `
      <svg viewBox="0 0 ${w} ${h}" style="width:100%;height:auto;display:block;">
        <defs>
          <linearGradient id="lossGrad" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="#0F766E" stop-opacity="0.34"/>
            <stop offset="100%" stop-color="#0F766E" stop-opacity="0.02"/>
          </linearGradient>
        </defs>
        <line x1="${padL}" y1="${h - padB}" x2="${w - padR}" y2="${h - padB}" stroke="#CBD5E1" stroke-width="1"/>
        <text x="6" y="${padT + 8}" fill="#64748B" font-size="10">${maxY.toFixed(1)}M</text>
        <text x="12" y="${h - padB}" fill="#64748B" font-size="10">0</text>
        <path d="${areaD}" fill="url(#lossGrad)"/>
        <path d="${lineD}" fill="none" stroke="#0F766E" stroke-width="2.6" stroke-linecap="round"/>
        ${dots}
        ${labels}
      </svg>
    `;
  }

  return {
    ROLE_FA,
    getUser,
    saveUser,
    escapeHtml,
    fmtNum,
    request,
    toast,
    smoothScrollTo,
    connectEvents,
    downloadTextFile,
    renderBoilerCurveSvg,
  };
})();
