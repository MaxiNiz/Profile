// Che, Vecino: código común a todas las páginas. Sin scripts en línea (CSP estricta).
(function () {
  "use strict";
  const ROOT = (document.getElementById("app-js") || {}).dataset?.root || "";
  window.CV_ROOT = ROOT;

  // ------------------------------------------------------------ Avisos
  function toast(msg, ms = 3500) {
    const t = document.getElementById("toast");
    if (!t) return;
    t.textContent = msg;
    t.hidden = false;
    clearTimeout(t._timer);
    t._timer = setTimeout(() => (t.hidden = true), ms);
  }
  window.cvToast = toast;

  document.addEventListener("htmx:responseError", (e) => {
    toast(e.detail.xhr.responseText || "Algo salió mal. Probá de nuevo.");
  });
  document.addEventListener("htmx:sendError", () => toast("Sin conexión. Probá cuando vuelva la señal."));

  // ------------------------------------------------------------ Compartir
  // La imagen se descarga ANTES del toque: Safari cancela navigator.share() si hay un fetch en el medio.
  function setupShare(root = document) {
    if (!navigator.share) return;
    root.querySelectorAll("[data-share]").forEach((btn) => {
      btn.hidden = false;
      if (btn.dataset.image && navigator.canShare && !btn._file) {
        fetch(btn.dataset.image).then((r) => (r.ok ? r.blob() : null)).then((blob) => {
          if (!blob) return;
          const file = new File([blob], "che-vecino.png", { type: "image/png" });
          if (navigator.canShare({ files: [file] })) btn._file = file;
        }).catch(() => {});
      }
    });
  }

  function share(btn) {
    const data = { title: "Che, Vecino", text: btn.dataset.text, url: btn.dataset.url };
    if (btn._file) data.files = [btn._file];
    navigator.share(data).catch((err) => {
      if (err && err.name === "AbortError") return;
      if (data.files) { delete data.files; navigator.share(data).catch(() => {}); return; }
      toast("No se pudo abrir el menú de compartir.");
    });
  }

  async function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text);
    const ta = document.createElement("textarea");
    ta.value = text; ta.setAttribute("readonly", ""); ta.className = "sr-only";
    document.body.appendChild(ta); ta.select();
    const ok = document.execCommand("copy"); ta.remove();
    if (!ok) throw new Error("copy");
  }

  document.addEventListener("click", async (e) => {
    const s = e.target.closest("[data-share]");
    if (s) { share(s); return; }
    const c = e.target.closest("[data-copy]");
    if (c) {
      try { await copyText(c.dataset.copy); toast("Link copiado"); }
      catch { toast("Copiá este link: " + c.dataset.copy, 6000); }
    }
  });
  document.addEventListener("htmx:afterSwap", (e) => setupShare(e.detail.target));

  // ------------------------------------------------------------ Cola sin conexión
  async function refreshQueue(tryFlush) {
    if (!window.cvQueue) return;
    const banners = document.querySelectorAll("[data-queue-banner]");
    let n = 0;
    try {
      if (tryFlush && navigator.onLine) {
        const { sent, left } = await window.cvQueue.flush();
        if (sent) toast(sent === 1 ? "Tu reporte guardado ya se envió. ¡Gracias!" : `Se enviaron ${sent} reportes guardados. ¡Gracias!`);
        n = left;
      } else {
        n = await window.cvQueue.count();
      }
    } catch { return; }
    banners.forEach((b) => {
      b.hidden = !n;
      b.textContent = n === 1
        ? "Tenés 1 reporte guardado. Se va a enviar solo cuando haya señal."
        : `Tenés ${n} reportes guardados. Se van a enviar solos cuando haya señal.`;
    });
  }
  window.cvRefreshQueue = refreshQueue;
  window.addEventListener("online", () => refreshQueue(true));

  // Subir la foto apenas se elige (sin botón extra). La foto se procesa en el servidor: se le borra el GPS.
  document.addEventListener("change", (e) => {
    const input = e.target.closest("[data-autosubmit]");
    if (!input || !input.files.length) return;
    toast("Subiendo la foto…", 8000);
    input.form.submit();
  });

  // ------------------------------------------------------------ Arranque
  document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll("[data-w]").forEach((el) => el.style.setProperty("--w", Math.min(100, Number(el.dataset.w) || 0) + "%"));
    setupShare();
    refreshQueue(true);
    if (new URLSearchParams(location.search).get("nuevo")) {
      toast("¡Listo! Tu reporte ya está en el mapa. Compartilo para sumar vecinos al reclamo.", 6000);
    }
    if (new URLSearchParams(location.search).get("foto")) {
      toast("¡Gracias! La foto ya está en el reclamo.", 5000);
    }
    if (new URLSearchParams(location.search).get("encolado")) {
      toast("Sin señal: guardamos tu reporte y lo enviamos apenas vuelva la conexión.", 6000);
    }
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register(`${ROOT}/sw.js`, { scope: `${ROOT}/` }).catch(() => {});
      navigator.serviceWorker.addEventListener("message", (e) => {
        if (e.data && e.data.type === "queue-flushed") refreshQueue(false);
      });
    }
  });
})();
