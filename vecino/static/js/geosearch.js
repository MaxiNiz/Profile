// Buscar una dirección mientras se escribe y mover el mapa ahí. Consulta a nuestro servidor (/api/buscar).
(function () {
  "use strict";
  const ROOT = window.CV_ROOT || (document.getElementById("app-js") || {}).dataset?.root || "";

  function setup(box) {
    const input = box.querySelector("input");
    const list = box.querySelector(".geo-results");
    const fill = box.dataset.fill ? document.getElementById(box.dataset.fill) : null;
    let timer = null, ctrl = null, hits = [], active = -1;

    function msg(text) {
      list.hidden = false;
      list.replaceChildren(Object.assign(document.createElement("li"), { className: "geo-msg", textContent: text }));
    }

    function choose(h) {
      const map = (window.cvMaps || {})[box.dataset.geosearch];
      if (map) map.setView([h.lat, h.lon], 18);
      if (fill && !fill.value) fill.value = h.label.split(",")[0];
      input.value = h.label;
      list.hidden = true;
      hits = [];
      if (window.cvToast) window.cvToast("Listo. Ajustá el pin si hace falta.");
    }

    function render() {
      list.hidden = false;
      list.replaceChildren(...hits.map((h, i) => {
        const li = document.createElement("li");
        const b = document.createElement("button");
        b.type = "button";
        b.textContent = h.label;
        if (i === active) b.classList.add("on");
        b.addEventListener("mousedown", (e) => e.preventDefault());
        b.addEventListener("click", () => choose(h));
        li.append(b);
        return li;
      }));
    }

    async function run() {
      const q = input.value.trim();
      if (q.length < 3) { list.hidden = true; return; }
      if (ctrl) ctrl.abort();
      ctrl = new AbortController();
      box.classList.add("busy");
      try {
        const r = await fetch(`${ROOT}/api/buscar?q=${encodeURIComponent(q)}`,
          { headers: { Accept: "application/json" }, signal: ctrl.signal });
        const data = await r.json().catch(() => null);
        if (!r.ok) { msg((data && data.error) || "El buscador no responde. Mové el mapa a mano."); return; }
        hits = data || [];
        active = -1;
        if (!hits.length) msg("Sin resultados todavía. Seguí escribiendo, o probá con la calle sin la altura.");
        else render();
      } catch (e) {
        if (e.name !== "AbortError") msg(navigator.onLine ? "El buscador no responde. Mové el mapa a mano." : "Sin conexión: mové el mapa a mano.");
      } finally {
        box.classList.remove("busy");
      }
    }

    input.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(run, 350); });
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter") { e.preventDefault(); if (hits.length) choose(hits[Math.max(active, 0)]); else run(); }
      else if (e.key === "ArrowDown" && hits.length) { e.preventDefault(); active = (active + 1) % hits.length; render(); }
      else if (e.key === "ArrowUp" && hits.length) { e.preventDefault(); active = (active - 1 + hits.length) % hits.length; render(); }
      else if (e.key === "Escape") { list.hidden = true; }
    });
    input.addEventListener("blur", () => setTimeout(() => (list.hidden = true), 150));
    input.addEventListener("focus", () => { if (hits.length) render(); });
  }

  document.addEventListener("DOMContentLoaded", () => document.querySelectorAll("[data-geosearch]").forEach(setup));
})();
