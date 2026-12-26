document.addEventListener("DOMContentLoaded", () => {
  const BCP47_MAP = {
    en: "en-IN",
    te: "te-IN",
    hi: "hi-IN",
    ta: "ta-IN",
    kn: "kn-IN",
    ml: "ml-IN",
    bn: "bn-IN",
    mr: "mr-IN",
    gu: "gu-IN",
    es: "es-ES",
  };

  async function fetchPlayerTexts() {
    const res = await fetch("/api/player-texts", { cache: "no-store" });
    const data = await res.json();
    return data.ok ? data : null;
  }

  function speakLive(text, langCode, rate, statusEl) {
    if (!("speechSynthesis" in window)) {
      if (statusEl) statusEl.textContent = "Browser speech synthesis is not supported in this browser.";
      return;
    }
    const clean = (text || "").trim();
    if (!clean) {
      if (statusEl) statusEl.textContent = "No text available to speak yet. Translate or upload first.";
      return;
    }
    window.speechSynthesis.cancel();
    const targetBcp = BCP47_MAP[langCode] || "en-US";
    const voices = window.speechSynthesis.getVoices();
    const matchedVoice =
      voices.find((v) => v.lang.toLowerCase().startsWith(langCode.toLowerCase())) ||
      voices.find((v) => v.lang.toLowerCase() === targetBcp.toLowerCase());

    const parts = clean.match(/[^.!?\n]+[.!?\n]*/g) || [clean];
    const chunks = [];
    let buf = "";
    parts.forEach((p) => {
      if ((buf + p).length <= 220) {
        buf += p;
      } else {
        if (buf.trim()) chunks.push(buf.trim());
        buf = p;
      }
    });
    if (buf.trim()) chunks.push(buf.trim());

    let idx = 0;
    function next() {
      if (idx >= chunks.length) {
        if (statusEl) statusEl.textContent = "Finished playing live speech.";
        return;
      }
      const utter = new SpeechSynthesisUtterance(chunks[idx]);
      utter.lang = targetBcp;
      utter.rate = rate || 1.0;
      if (matchedVoice) utter.voice = matchedVoice;
      utter.onend = () => {
        idx += 1;
        next();
      };
      utter.onerror = () => {
        if (statusEl) statusEl.textContent = "Live speech playback stopped.";
      };
      window.speechSynthesis.speak(utter);
    }

    if (statusEl) {
      statusEl.textContent = matchedVoice
        ? `Playing live speech (${matchedVoice.name})...`
        : `Playing live speech (${targetBcp})...`;
    }
    next();
  }

  // Audio synthesis buttons on the player page
  document.querySelectorAll("[data-generate-audio]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const track = btn.getAttribute("data-generate-audio");
      const statusEl = document.getElementById(`status-${track}`);
      const audioEl = document.getElementById(`audio-${track}`);
      const downloadEl = document.getElementById(`download-${track}`);
      const originalLabel = btn.textContent;
      const startedAt = performance.now();

      btn.disabled = true;
      btn.textContent = "Generating...";
      if (statusEl) statusEl.textContent = "Generating MP3 audio...";

      try {
        const res = await fetch("/api/generate-audio", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ track }),
        });
        const data = await res.json();
        const elapsed = ((performance.now() - startedAt) / 1000).toFixed(2);
        if (!data.ok) {
          if (statusEl) {
            statusEl.textContent =
              data.error ||
              "Server MP3 generation was unavailable. Click Play Live Speech to listen immediately!";
          }
        } else {
          if (audioEl) {
            audioEl.src = data.url;
            audioEl.style.display = "block";
            audioEl.load();
            audioEl.play().catch(() => {});
          }
          if (downloadEl) {
            downloadEl.href = data.download_url || data.url;
            downloadEl.setAttribute("download", data.filename);
            downloadEl.style.display = "inline-flex";
          }
          if (statusEl) {
            statusEl.textContent = data.warning
              ? `${data.warning} Ready in ${elapsed}s: ${data.filename}`
              : `Ready in ${elapsed}s (${data.engine || "MP3"}): ${data.filename}`;
          }
        }
      } catch {
        if (statusEl) {
          statusEl.textContent = "Network error while generating MP3. Try Play Live Speech instead.";
        }
      } finally {
        btn.disabled = false;
        btn.textContent = originalLabel;
      }
    });
  });

  // Instant browser live speech buttons (zero 429 rate limits)
  document.querySelectorAll("[data-speak-live]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const track = btn.getAttribute("data-speak-live");
      const statusEl = document.getElementById(`status-${track}`);
      const speedSelect = document.querySelector(`[data-live-speed="${track}"]`);
      const rate = speedSelect ? parseFloat(speedSelect.value) || 1.0 : 1.0;

      try {
        const texts = await fetchPlayerTexts();
        const entry = texts ? texts[track] : null;
        if (!entry || !entry.text) {
          if (statusEl) statusEl.textContent = "No text available for this track yet.";
          return;
        }
        speakLive(entry.text, entry.lang, rate, statusEl);
      } catch {
        if (statusEl) statusEl.textContent = "Could not load text for live playback.";
      }
    });
  });

  document.querySelectorAll("[data-stop-live]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const track = btn.getAttribute("data-stop-live");
      const statusEl = document.getElementById(`status-${track}`);
      if ("speechSynthesis" in window) window.speechSynthesis.cancel();
      const audioEl = document.getElementById(`audio-${track}`);
      if (audioEl) {
        audioEl.pause();
        audioEl.currentTime = 0;
      }
      if (statusEl) statusEl.textContent = "Playback stopped.";
    });
  });

  // Playback speed controls
  document.querySelectorAll("[data-speed-target]").forEach((select) => {
    select.addEventListener("change", () => {
      const targetId = select.getAttribute("data-speed-target");
      const audioEl = document.getElementById(targetId);
      if (audioEl) {
        audioEl.playbackRate = parseFloat(select.value) || 1.0;
      }
    });
  });

  // Document Q&A chat form on features page
  const chatForm = document.getElementById("pdf-chat-form");
  if (chatForm) {
    chatForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const input = document.getElementById("chat-question");
      const log = document.getElementById("chat-log");
      const question = input.value.trim();
      if (!question) return;

      const userMsg = document.createElement("div");
      userMsg.className = "card";
      userMsg.style.background = "#eff6ff";
      userMsg.style.padding = "12px 16px";
      userMsg.textContent = `You: ${question}`;
      log.appendChild(userMsg);
      input.value = "";

      try {
        const res = await fetch("/api/chat", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ question }),
        });
        const data = await res.json();
        const botMsg = document.createElement("div");
        botMsg.className = "card";
        botMsg.style.padding = "12px 16px";
        botMsg.textContent = data.ok ? `Document: ${data.answer}` : `Notice: ${data.error}`;
        log.appendChild(botMsg);
      } catch {
        const errMsg = document.createElement("div");
        errMsg.className = "card";
        errMsg.style.padding = "12px 16px";
        errMsg.textContent = "Could not reach the server. Please try again.";
        log.appendChild(errMsg);
      }
    });
  }

  // Interactive Quiz on features page (backed by modules/quizz.py)
  const quizContainer = document.getElementById("quiz-container");
  if (quizContainer) {
    const scoreEl = document.getElementById("quiz-score");
    const checkBtn = document.getElementById("quiz-check-btn");
    const resetBtn = document.getElementById("quiz-reset-btn");
    const selectedAnswers = {};

    quizContainer.querySelectorAll(".quiz-question").forEach((qBlock) => {
      const qid = qBlock.getAttribute("data-qid");
      const options = qBlock.querySelectorAll(".quiz-option");
      options.forEach((btn) => {
        btn.addEventListener("click", () => {
          options.forEach((b) => b.classList.remove("selected"));
          btn.classList.add("selected");
          selectedAnswers[qid] = parseInt(btn.getAttribute("data-option-index"), 10);
        });
      });
    });

    if (checkBtn) {
      checkBtn.addEventListener("click", async () => {
        try {
          const res = await fetch("/api/quiz", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ answers: selectedAnswers }),
          });
          const data = await res.json();
          if (!data.ok) return;

          if (scoreEl) {
            scoreEl.textContent = `Score: ${data.correct} / ${data.total} (${data.percentage}%)`;
          }

          data.results.forEach((r) => {
            const block = quizContainer.querySelector(`.quiz-question[data-qid="${r.id}"]`);
            if (!block) return;
            const feedback = block.querySelector(".quiz-feedback");
            if (feedback) feedback.style.display = "block";
            block.querySelectorAll(".quiz-option").forEach((btn) => {
              const idx = parseInt(btn.getAttribute("data-option-index"), 10);
              btn.classList.remove("selected", "correct", "wrong");
              if (idx === r.correct_index) btn.classList.add("correct");
              else if (idx === r.picked && !r.is_correct) btn.classList.add("wrong");
            });
          });
        } catch {
          if (scoreEl) scoreEl.textContent = "Could not score quiz right now.";
        }
      });
    }

    if (resetBtn) {
      resetBtn.addEventListener("click", () => {
        Object.keys(selectedAnswers).forEach((k) => delete selectedAnswers[k]);
        if (scoreEl) scoreEl.textContent = "";
        quizContainer.querySelectorAll(".quiz-option").forEach((btn) => {
          btn.classList.remove("selected", "correct", "wrong");
        });
        quizContainer.querySelectorAll(".quiz-feedback").forEach((el) => {
          el.style.display = "none";
        });
      });
    }
  }
});
