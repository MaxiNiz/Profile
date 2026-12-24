// JS propio mínimo (la CSP no permite scripts inline).

function updateCountdowns(root = document) {
  root.querySelectorAll("[data-countdown]").forEach((el) => {
    const target = new Date(el.dataset.countdown + "T08:00:00-03:00");
    const days = Math.max(0, Math.ceil((target - new Date()) / 86400000));
    const num = el.querySelector("[data-days]");
    if (num) num.textContent = days;
  });
}

function showToast(msg) {
  const t = document.getElementById("toast");
  if (!t) return;
  t.textContent = msg;
  t.hidden = false;
  clearTimeout(t._timer);
  t._timer = setTimeout(() => (t.hidden = true), 3500);
}

// El botón "Compartir" abre el menú nativo del celular (Instagram, WhatsApp, etc.).
// La imagen se descarga ANTES del toque: Safari cancela navigator.share() si entre el toque
// y la llamada hay un fetch, porque pierde el "gesto del usuario".
function setupNativeShare(root = document) {
  if (!navigator.share) return;
  root.querySelectorAll("[data-share-native]").forEach((btn) => {
    btn.hidden = false;
    if (btn.dataset.image && navigator.canShare && !btn._file) {
      fetch(btn.dataset.image)
        .then((r) => (r.ok ? r.blob() : null))
        .then((blob) => {
          if (!blob) return;
          const file = new File([blob], "vota-informado.png", { type: "image/png" });
          if (navigator.canShare({ files: [file] })) btn._file = file;
        })
        .catch(() => {});
    }
  });
}

function nativeShare(btn) {
  const data = { title: "Votá Informado", text: btn.dataset.text, url: btn.dataset.url };
  if (btn._file) data.files = [btn._file];
  // Sin await antes de share(): se llama dentro del mismo toque.
  navigator.share(data).catch((err) => {
    if (err && err.name === "AbortError") return; // el usuario cerró el menú
    if (data.files) {
      // Algunos destinos no aceptan archivo + link: reintenta solo con el link.
      delete data.files;
      navigator.share(data).catch(() => {});
      return;
    }
    showToast("No se pudo abrir el menú de compartir.");
  });
}

// Copiar al portapapeles. navigator.clipboard solo existe en HTTPS (o localhost):
// si entrás desde otra PC o el celular por IP local, usa el método clásico.
async function copyText(text) {
  if (navigator.clipboard && window.isSecureContext) {
    await navigator.clipboard.writeText(text);
    return;
  }
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.setAttribute("readonly", "");
  ta.className = "sr-only";
  document.body.appendChild(ta);
  ta.select();
  const ok = document.execCommand("copy");
  ta.remove();
  if (!ok) throw new Error("copy failed");
}

document.addEventListener("htmx:responseError", (e) => {
  showToast(e.detail.xhr.responseText || "Algo salió mal. Probá de nuevo.");
});

// Barras de escrutinio y del tablero: el ancho viaja en data-w (la CSP no permite estilos en línea,
// pero sí que el propio JS los asigne).
function setupBars(root = document) {
  root.querySelectorAll("[data-w]").forEach((el) => {
    const w = Math.max(0, Math.min(100, Number(el.dataset.w) || 0));
    el.style.setProperty("--w", w + "%");
  });
}

// Racha de la pregunta del día: se guarda solo en este navegador.
function readStreak() {
  try { return JSON.parse(localStorage.getItem("vota_racha") || "{}"); } catch { return {}; }
}
function todayAR() {
  const d = new Date(Date.now() - 3 * 3600 * 1000);
  return d.toISOString().slice(0, 10);
}
function showStreak(root = document) {
  const mark = root.querySelector ? root.querySelector("[data-streak-mark]") : null;
  let st = readStreak();
  if (mark) {
    const today = todayAR();
    if (st.last !== today) {
      const yesterday = new Date(Date.now() - 27 * 3600 * 1000).toISOString().slice(0, 10);
      st = { last: today, days: st.last === yesterday ? (st.days || 0) + 1 : 1 };
      try { localStorage.setItem("vota_racha", JSON.stringify(st)); } catch {}
    }
  }
  document.querySelectorAll("[data-streak]").forEach((el) => {
    if (!st.days) return;
    el.hidden = false;
    const b = el.querySelector("b");
    if (b) b.textContent = st.days;
    el.lastChild.textContent = st.days === 1 ? " día" : " días";
  });
}

// Contenido que llega por HTMX (resultados) también necesita activar sus botones.
document.addEventListener("htmx:afterSwap", (e) => {
  setupNativeShare(e.detail.target);
  updateCountdowns(e.detail.target);
  setupBars(e.detail.target);
  showStreak(e.detail.target);
});

document.addEventListener("DOMContentLoaded", () => {
  updateCountdowns();
  setupNativeShare();
  setupBars();
  showStreak();

  document.addEventListener("click", async (e) => {
    const share = e.target.closest("[data-share-native]");
    if (share) {
      nativeShare(share);
      return;
    }
    const copy = e.target.closest("[data-copy]");
    if (copy) {
      try {
        await copyText(copy.dataset.copy);
        showToast("Link copiado");
      } catch {
        showToast("Copiá este link: " + copy.dataset.copy);
      }
    }
  });

  const search = document.querySelector("[data-filter]");
  if (search) {
    search.addEventListener("input", () => {
      const q = search.value.trim().toLowerCase();
      document.querySelectorAll(search.dataset.filter).forEach((el) => {
        el.hidden = Boolean(q) && !el.dataset.text.includes(q);
      });
    });
  }
});

// Alias recordado: "Cambiar" muestra el campo para editarlo.
document.addEventListener("click", (ev) => {
  const btn = ev.target.closest("[data-alias-edit]");
  if (!btn) return;
  const form = btn.closest("form") || document;
  const field = form.querySelector("[data-alias-field]");
  const box = form.querySelector("[data-alias-box]");
  if (!field) return;
  field.classList.remove("is-collapsed");
  if (box) box.hidden = true;
  const input = field.querySelector("input");
  if (input) { input.focus(); input.select(); }
});

// Después de cada pregunta o del resultado, la tarjeta queda a la vista (no tapada por el encabezado fijo).
document.body && document.body.addEventListener("htmx:afterSwap", (ev) => {
  const t = ev.detail && ev.detail.target;
  if (!t || t.id !== "quiz") return;
  const top = t.getBoundingClientRect().top;
  const header = document.querySelector(".site-header, header");
  const offset = header ? header.getBoundingClientRect().height + 12 : 12;
  if (top < offset || top > window.innerHeight * 0.6) {
    window.scrollTo({ top: window.scrollY + top - offset, behavior: "smooth" });
  }
});
