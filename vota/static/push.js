// Avisos push del navegador. Mismo archivo en Votá Informado y Che Vecino.
// Botones: <button data-push> (activar/desactivar). Textos de estado: [data-push-state]. Cajas: [data-push-box].
// La clave pública VAPID y las URLs vienen en el <script> que carga este archivo (data-key, data-root).
(function () {
  const me = document.currentScript;
  const KEY = me && me.dataset.key;
  const ROOT = (me && me.dataset.root) || "";
  if (!KEY) return;

  const ua = navigator.userAgent;
  const isIOS = /iphone|ipad|ipod/i.test(ua) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  const standalone = window.matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
  const supported = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

  function b64ToBytes(s) {
    const pad = "=".repeat((4 - (s.length % 4)) % 4);
    const raw = atob((s + pad).replace(/-/g, "+").replace(/_/g, "/"));
    return Uint8Array.from(raw, (c) => c.charCodeAt(0));
  }

  async function post(path, body) {
    const res = await fetch(`${ROOT}${path}`, {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
  }

  async function registration() {
    const reg = await navigator.serviceWorker.getRegistration(`${ROOT}/`);
    return reg || navigator.serviceWorker.ready;
  }

  function paint(state) {
    const texts = {
      on: "Avisos activados en este dispositivo.",
      off: "",
      denied: "Bloqueaste los avisos para esta web. Para activarlos, tocá el candado de la barra de direcciones y permití las notificaciones.",
      ios: "En iPhone los avisos funcionan con la app instalada: tocá Compartir y después “Agregar a inicio”. Después abrila desde el ícono y activalos.",
      unsupported: "Este navegador no permite avisos. Probá con Chrome, Edge, Firefox o Safari actualizado.",
      busy: "Un momento…",
      error: "No se pudo activar. Probá de nuevo en un rato.",
    };
    document.querySelectorAll("[data-push]").forEach((b) => {
      b.hidden = state === "ios" || state === "unsupported" || state === "denied";
      b.disabled = state === "busy";
      b.textContent = state === "on" ? (b.dataset.offLabel || "Desactivar avisos") : (b.dataset.onLabel || "Activar avisos");
      b.setAttribute("aria-pressed", state === "on" ? "true" : "false");
    });
    document.querySelectorAll("[data-push-state]").forEach((el) => {
      el.textContent = texts[state] || "";
      el.hidden = !texts[state];
    });
    document.querySelectorAll("[data-push-test]").forEach((b) => { b.hidden = state !== "on"; });
    document.querySelectorAll("[data-push-box]").forEach((el) => {
      // La caja de invitación se esconde si ya están activados (salvo en el perfil, que muestra el estado).
      // Fuera del perfil, la invitación desaparece si ya están activados o si el navegador los bloqueó.
      const keep = el.hasAttribute("data-push-keep");
      el.hidden = state === "unsupported" || (!keep && (state === "on" || state === "denied"));
    });
  }

  async function current() {
    if (!supported) return isIOS && !standalone ? "ios" : "unsupported";
    if (Notification.permission === "denied") return "denied";
    const reg = await registration();
    const sub = reg && (await reg.pushManager.getSubscription());
    return sub ? "on" : "off";
  }

  async function enable() {
    paint("busy");
    try {
      const perm = await Notification.requestPermission();
      if (perm !== "granted") { paint(perm === "denied" ? "denied" : "off"); return; }
      const reg = await registration();
      let sub = await reg.pushManager.getSubscription();
      if (!sub) sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64ToBytes(KEY) });
      await post("/push/suscribir", sub.toJSON());
      try { sessionStorage.setItem("push-sync", "1"); } catch (e) {}
      paint("on");
    } catch (e) {
      paint("error");
      setTimeout(() => current().then(paint), 4000);
    }
  }

  async function disable() {
    paint("busy");
    try {
      const reg = await registration();
      const sub = reg && (await reg.pushManager.getSubscription());
      if (sub) {
        await post("/push/baja", { endpoint: sub.endpoint }).catch(() => {});
        await sub.unsubscribe();
      }
      paint("off");
    } catch (e) {
      paint("error");
    }
  }

  document.addEventListener("click", async (ev) => {
    const t = ev.target.closest("[data-push-test]");
    if (!t) return;
    ev.preventDefault();
    t.disabled = true;
    try {
      const reg = await registration();
      const sub = reg && (await reg.pushManager.getSubscription());
      if (sub) await post("/push/prueba", { endpoint: sub.endpoint });
      t.textContent = "Enviado: tiene que llegar en unos segundos";
    } catch (e) {
      t.textContent = "No se pudo enviar. Desactivá y volvé a activar los avisos.";
    }
    setTimeout(() => { t.disabled = false; t.textContent = t.dataset.label || "Mandarme un aviso de prueba"; }, 6000);
  });

  document.addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-push]");
    if (!b) return;
    ev.preventDefault();
    current().then((s) => (s === "on" ? disable() : enable()));
  });

  // Contenido que llega por HTMX (por ejemplo, después de sumar un reclamo).
  document.body && document.body.addEventListener("htmx:afterSwap", () => current().then(paint));

  current().then(async (state) => {
    paint(state);
    // Una vez por sesión se vuelve a mandar la suscripción: así queda unida a la cuenta si después entraste.
    if (state === "on") {
      try {
        if (sessionStorage.getItem("push-sync")) return;
        const reg = await registration();
        const sub = await reg.pushManager.getSubscription();
        if (sub) { await post("/push/suscribir", sub.toJSON()); sessionStorage.setItem("push-sync", "1"); }
      } catch (e) {}
    }
  });
})();
