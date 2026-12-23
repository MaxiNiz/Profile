// Descargar la app (PWA): aviso automático, botones "Descargar app" e instrucciones para iPhone.
// Mismo archivo en Che Vecino y Votá Informado. Se configura con data-* en la etiqueta <script>:
//   data-root (prefijo de la app), data-name (nombre), data-icon (ícono 192 px), data-delay (segundos).
(function () {
  "use strict";
  const me = document.currentScript;
  const ROOT = me.dataset.root || "";
  const NAME = me.dataset.name || "la app";
  const ICON = me.dataset.icon || "";
  const DELAY = Number(me.dataset.delay || 7) * 1000;
  const QR = me.dataset.qr || "";
  const KEY = `pwa-aviso:${ROOT || "/"}`;
  const PAUSE_DAYS = 7;

  let deferred = null;
  const ua = navigator.userAgent;
  const isIOS = /iphone|ipad|ipod/i.test(ua) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  const isMobile = isIOS || /android|mobile/i.test(ua);
  const isSafariMac = !isMobile && /safari/i.test(ua) && !/chrome|chromium|edg|opr|firefox/i.test(ua);
  const isStandalone = () => window.matchMedia("(display-mode: standalone)").matches || window.navigator.standalone === true;

  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    deferred = e;
  });
  window.addEventListener("appinstalled", () => {
    deferred = null;
    close();
    try { localStorage.setItem(KEY, "instalada"); } catch {}
  });

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text) n.textContent = text;
    return n;
  }

  let sheet = null;
  function close() {
    if (!sheet) return;
    sheet.remove();
    sheet = null;
  }

  function snooze() {
    try { localStorage.setItem(KEY, String(Date.now())); } catch {}
    close();
  }

  function open(fromButton) {
    if (isStandalone()) {
      if (fromButton) showMessage("Ya estás usando la app instalada.");
      return;
    }
    close();
    sheet = el("div", "pwa-sheet");
    sheet.setAttribute("role", "dialog");
    sheet.setAttribute("aria-modal", "true");
    sheet.setAttribute("aria-label", `Descargar ${NAME}`);
    const box = el("div", "pwa-box");
    const head = el("div", "pwa-head");
    if (ICON) {
      const img = el("img", "pwa-icon");
      img.src = ICON;
      img.alt = "";
      head.append(img);
    }
    const titles = el("div");
    titles.append(el("strong", "pwa-title", `¿Querés descargar ${NAME}?`),
      el("span", "pwa-sub", "Gratis, sin tienda y ocupa muy poco. Se abre como una app y se actualiza sola."));
    head.append(titles);
    box.append(head);

    const actions = el("div", "pwa-actions");
    const no = el("button", "pwa-btn pwa-no", "Ahora no");
    no.type = "button";
    no.addEventListener("click", snooze);

    if (deferred) {
      // Chrome, Edge y Android: instalación de un toque (también en la computadora).
      const yes = el("button", "pwa-btn pwa-yes", isMobile ? "Descargar" : "Instalar en esta computadora");
      yes.type = "button";
      yes.addEventListener("click", async () => {
        const ev = deferred;
        deferred = null;
        ev.prompt();
        const choice = await ev.userChoice.catch(() => null);
        if (choice && choice.outcome === "accepted") {
          try { localStorage.setItem(KEY, "instalada"); } catch {}
        }
        close();
      });
      actions.append(no, yes);
    } else if (isIOS) {
      const steps = el("ol", "pwa-steps");
      steps.append(
        el("li", "", "Abrí esta página en Safari."),
        el("li", "", "Tocá el botón Compartir (el cuadrado con la flecha hacia arriba)."),
        el("li", "", "Elegí \"Agregar a inicio\" y después \"Agregar\"."));
      box.append(steps);
      const ok = el("button", "pwa-btn pwa-yes", "Entendido");
      ok.type = "button";
      ok.addEventListener("click", snooze);
      actions.append(ok);
    } else if (isMobile) {
      const steps = el("ol", "pwa-steps");
      steps.append(
        el("li", "", "Abrí esta página con Chrome."),
        el("li", "", "Tocá el menú ⋮ y elegí \"Instalar aplicación\" o \"Agregar a la pantalla principal\"."));
      box.append(steps);
      const ok = el("button", "pwa-btn pwa-yes", "Entendido");
      ok.type = "button";
      ok.addEventListener("click", snooze);
      actions.append(ok);
    } else {
      // Computadora sin instalación directa (Firefox, Safari o ya instalada): QR para el celular y el camino fácil.
      const wrap = el("div", "pwa-desk");
      if (QR) {
        const qr = el("img", "pwa-qr");
        qr.src = QR;
        qr.alt = "Código QR para abrir la app en el celular";
        qr.width = 132; qr.height = 132;
        wrap.append(qr);
      }
      const txt = el("div", "pwa-desk-text");
      txt.append(el("strong", "", "En el celular"),
        el("p", "", "Apuntá la cámara al código y tocá \"Descargar app\"."),
        el("strong", "", "En esta computadora"),
        el("p", "", isSafariMac
          ? "En Safari: menú Archivo y después \"Agregar al Dock\"."
          : "Abrí esta página en Chrome o Edge y tocá \"Descargar app\": se instala con un clic."));
      wrap.append(txt);
      box.append(wrap);
      const copy = el("button", "pwa-btn pwa-no", "Copiar link");
      copy.type = "button";
      copy.addEventListener("click", async () => {
        try { await navigator.clipboard.writeText(location.origin + ROOT + "/app"); showMessage("Link copiado"); }
        catch { showMessage(location.origin + ROOT + "/app"); }
      });
      const ok = el("button", "pwa-btn pwa-yes", "Listo");
      ok.type = "button";
      ok.addEventListener("click", snooze);
      actions.append(copy, ok);
    }
    box.append(actions);
    sheet.append(box);
    sheet.addEventListener("click", (e) => { if (e.target === sheet) snooze(); });
    document.addEventListener("keydown", function esc(e) {
      if (e.key === "Escape") { snooze(); document.removeEventListener("keydown", esc); }
    });
    document.body.append(sheet);
    (actions.querySelector(".pwa-yes") || no).focus();
  }

  function showMessage(msg) {
    const t = document.getElementById("toast");
    if (!t) return;
    t.textContent = msg;
    t.hidden = false;
    setTimeout(() => (t.hidden = true), 3500);
  }

  function shouldAsk() {
    if (isStandalone()) return false;
    let v = null;
    try { v = localStorage.getItem(KEY); } catch { return false; }
    if (v === "instalada") return false;
    if (v && Date.now() - Number(v) < PAUSE_DAYS * 86400000) return false;
    return true;
  }

  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-app-download]");
    if (!b) return;
    e.preventDefault();
    open(true);
  });

  document.addEventListener("DOMContentLoaded", () => {
    if (isStandalone()) document.querySelectorAll("[data-app-download]").forEach((b) => (b.hidden = true));
    // El aviso aparece solo: en Android cuando el navegador confirma que se puede instalar; en iPhone siempre.
    // data-auto="0": no se ofrece sola, solo con el botón (para el perfil, que leen reclutadores).
    if (me.dataset.auto !== "0") setTimeout(() => {
      if (!shouldAsk() || sheet) return;
      if (deferred || isIOS) open(false);
    }, DELAY);
    if ("serviceWorker" in navigator && me.dataset.sw) {
      navigator.serviceWorker.register(me.dataset.sw, { scope: `${ROOT}/` }).catch(() => {});
    }
  });
})();
