window.VoiceWidget = (() => {
  function fmtTime(sec) {
    const m = String(Math.floor(sec / 60)).padStart(2, "0");
    const s = String(sec % 60).padStart(2, "0");
    return `${m}:${s}`;
  }

  function pickMimeType() {
    if (typeof MediaRecorder === "undefined") return "";
    const candidates = [
      "audio/webm;codecs=opus",
      "audio/webm",
      "audio/mp4",
      "audio/ogg;codecs=opus",
    ];
    for (const c of candidates) {
      if (MediaRecorder.isTypeSupported(c)) return c;
    }
    return "";
  }

  /**
   * Mounts a dedicated 3D Voice Recorder with:
   * - Explicit Start button (🎙️ شروع ضبط ویس)
   * - Explicit Stop button (⏹️ قطع ویس)
   * - Live recording timer (00:00) + blinking dot
   * - Audio playback preview
   * - Audio file upload fallback (📁 آپلود ویس)
   */
  function mount(config) {
    const root = document.getElementById(config.containerId);
    if (!root) return;

    const title = config.title || "گزارش صوتی فارسی";
    const subtitle = config.subtitle || "دکمه شروع ضبط را بزنید و پس از پایان روی «قطع ویس» کلیک کنید";
    const uid = config.containerId;

    root.innerHTML = `
      <div class="voice-bento" id="${uid}-card">
        <img src="/static/assets/icons3d/voice_3d.svg" class="voice-3d-img" alt="میکروفون سه‌بعدی" />
        <div class="bento-title" style="margin-bottom:0.12rem;">${FactoryAPI.escapeHtml(title)}</div>
        <div class="bento-sub" id="${uid}-status" style="margin-bottom:0.55rem;">${FactoryAPI.escapeHtml(subtitle)}</div>

        <div class="voice-timer hidden" id="${uid}-timer">
          <span class="rec-dot"></span>
          <span>در حال ضبط:</span>
          <strong id="${uid}-clock">00:00</strong>
        </div>

        <div class="voice-btn-row">
          <button type="button" class="btn btn-primary btn-sm" id="${uid}-start">🎙️ شروع ضبط</button>
          <button type="button" class="btn btn-danger btn-sm" id="${uid}-stop" disabled>⏹️ قطع ویس</button>
        </div>

        <div style="margin-top:0.48rem;display:flex;align-items:center;justify-content:center;gap:0.45rem;flex-wrap:wrap;">
          <label class="voice-upload-lbl" for="${uid}-file">📁 یا آپلود فایل صوتی</label>
          <input type="file" id="${uid}-file" accept="audio/*,.wav,.mp3,.m4a,.ogg,.webm" class="hidden" />
        </div>

        <audio id="${uid}-player" controls class="voice-player hidden"></audio>
      </div>
    `;

    const card = document.getElementById(`${uid}-card`);
    const statusEl = document.getElementById(`${uid}-status`);
    const timerBox = document.getElementById(`${uid}-timer`);
    const clockEl = document.getElementById(`${uid}-clock`);
    const startBtn = document.getElementById(`${uid}-start`);
    const stopBtn = document.getElementById(`${uid}-stop`);
    const fileInput = document.getElementById(`${uid}-file`);
    const playerEl = document.getElementById(`${uid}-player`);

    let isRecording = false;
    let mediaRecorder = null;
    let activeStream = null;
    let speechRec = null;
    let audioChunks = [];
    let speechFinalText = "";
    let speechInterimText = "";
    let seconds = 0;
    let timerId = null;
    let useGroqMode = false;

    function startTimer() {
      seconds = 0;
      clockEl.textContent = "00:00";
      timerBox.classList.remove("hidden");
      clearInterval(timerId);
      timerId = setInterval(() => {
        seconds += 1;
        clockEl.textContent = fmtTime(seconds);
      }, 1000);
    }

    function stopTimer() {
      clearInterval(timerId);
      timerId = null;
      timerBox.classList.add("hidden");
    }

    function setRecordingUI(active, msg) {
      isRecording = active;
      card.classList.toggle("recording", active);
      startBtn.disabled = active;
      stopBtn.disabled = !active;
      if (msg) statusEl.textContent = msg;
      if (active) startTimer();
      else stopTimer();
    }

    async function sendAudioBlob(blob, filename) {
      statusEl.textContent = "⏳ در حال تبدیل ویس فارسی به متن (Groq Whisper)...";
      const fd = new FormData();
      fd.append("file", blob, filename || "voice.webm");
      try {
        const res = await FactoryAPI.request("/api/transcribe", { method: "POST", body: fd });
        if (res.success && res.text) {
          statusEl.textContent = "✅ ویس فارسی با موفقیت به متن تبدیل شد";
          FactoryAPI.toast("🎙️ گزارش صوتی با موفقیت به متن فارسی تبدیل شد!");
          if (typeof config.onTranscript === "function") {
            await config.onTranscript(res.text);
          }
        } else {
          statusEl.textContent = res.message || "خطا در تبدیل ویس";
          FactoryAPI.toast(res.message || "خطا در تبدیل ویس", "warn");
        }
      } catch (err) {
        statusEl.textContent = err.message;
        FactoryAPI.toast(err.message, "err");
      }
    }

    startBtn.addEventListener("click", async () => {
      if (isRecording) return;

      // Check secure context (getUserMedia requires localhost or HTTPS)
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        const msg = "مرورگر روی این آدرس اجازه میکروفون نمی‌دهد (از localhost:8000 یا آپلود فایل صوتی استفاده کنید).";
        statusEl.textContent = msg;
        FactoryAPI.toast(msg, "warn");
        return;
      }

      // Check whether Groq API key is active on backend
      useGroqMode = false;
      try {
        const st = await FactoryAPI.request("/api/settings");
        useGroqMode = !!st.settings.has_groq_key;
      } catch {}

      try {
        activeStream = await navigator.mediaDevices.getUserMedia({ audio: true });
      } catch (err) {
        const msg = "دسترسی میکروفون رد شد — روی آیکون قفل/تنظیمات کنار آدرس مرورگر، Microphone را Allow کنید.";
        statusEl.textContent = msg;
        FactoryAPI.toast(msg, "err");
        return;
      }

      // Always start MediaRecorder so user gets real audio capture + Stop button + Playback!
      audioChunks = [];
      speechFinalText = "";
      speechInterimText = "";
      const mime = pickMimeType();
      mediaRecorder = mime ? new MediaRecorder(activeStream, { mimeType: mime }) : new MediaRecorder(activeStream);
      mediaRecorder.ondataavailable = (e) => {
        if (e.data && e.data.size > 0) audioChunks.push(e.data);
      };

      mediaRecorder.onstop = async () => {
        if (activeStream) {
          activeStream.getTracks().forEach((t) => t.stop());
          activeStream = null;
        }
        const finalBlob = new Blob(audioChunks, { type: mime || "audio/webm" });
        if (finalBlob.size > 0) {
          const url = URL.createObjectURL(finalBlob);
          playerEl.src = url;
          playerEl.classList.remove("hidden");
        }

        if (useGroqMode) {
          const ext = (mime || "").includes("mp4") ? "m4a" : "webm";
          await sendAudioBlob(finalBlob, `voice_${Date.now()}.${ext}`);
        } else {
          const spoken = `${speechFinalText} ${speechInterimText}`.trim();
          if (spoken) {
            statusEl.textContent = "✅ صدای فارسی با موتور مرورگر تبدیل شد";
            FactoryAPI.toast("🎙️ گزارش صوتی به متن تبدیل شد!");
            if (typeof config.onTranscript === "function") {
              await config.onTranscript(spoken);
            }
          } else {
            const msg = "صدا ضبط شد (قابل پخش در زیر)، اما کلید GROQ_API_KEY در فایل .env یا پنل سرپرست خالی است و تبدیل مرورگر متنی نگرفت.";
            statusEl.textContent = msg;
            FactoryAPI.toast("صدا ضبط شد — برای تبدیل دقیق فارسی کلید Groq را در .env یا پنل سرپرست قرار دهید.", "warn");
          }
        }
      };

      mediaRecorder.start(250);

      // If Groq key is not set yet, also attach continuous Web Speech API (fa-IR) in parallel!
      if (!useGroqMode) {
        const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
        if (SpeechRec) {
          try {
            speechRec = new SpeechRec();
            speechRec.lang = "fa-IR";
            speechRec.continuous = true;
            speechRec.interimResults = true;
            speechRec.onresult = (event) => {
              let fin = "";
              let inter = "";
              for (let i = 0; i < event.results.length; i++) {
                const txt = event.results[i][0].transcript;
                if (event.results[i].isFinal) fin += txt + " ";
                else inter += txt;
              }
              speechFinalText = fin.trim();
              speechInterimText = inter.trim();
              const livePreview = `${speechFinalText} ${speechInterimText}`.trim();
              if (livePreview) {
                statusEl.textContent = `🗣️ «${livePreview.slice(0, 75)}»`;
              }
            };
            speechRec.onerror = (ev) => {
              if (ev.error === "network") {
                statusEl.textContent = "🔴 در حال ضبط صدا (برای تبدیل خودکار مرورگر فیلترشکن لازم است؛ پس از پایان «قطع ویس» را بزنید)";
              }
            };
            speechRec.start();
          } catch {}
        }
      }

      setRecordingUI(
        true,
        useGroqMode
          ? "🔴 در حال ضبط ویس فارسی (Groq Whisper)... پس از پایان «قطع ویس» را بزنید"
          : "🔴 در حال ضبط ویس فارسی... پس از پایان دکمه «قطع ویس» را بزنید"
      );
    });

    stopBtn.addEventListener("click", () => {
      if (!isRecording) return;
      if (speechRec) {
        try { speechRec.stop(); } catch {}
        speechRec = null;
      }
      setRecordingUI(false, "⏳ در حال پردازش صدای ضبط‌شده...");
      if (mediaRecorder && mediaRecorder.state !== "inactive") {
        mediaRecorder.stop();
      }
    });

    fileInput.addEventListener("change", async (e) => {
      const f = e.target.files && e.target.files[0];
      if (!f) return;
      const url = URL.createObjectURL(f);
      playerEl.src = url;
      playerEl.classList.remove("hidden");
      await sendAudioBlob(f, f.name);
      fileInput.value = "";
    });
  }

  return { mount };
})();
