// Mapa de portada: carga los reportes visibles según la zona del mapa.
(function () {
  "use strict";
  document.addEventListener("DOMContentLoaded", () => {
    const el = document.getElementById("map");
    if (!el || !window.L) return;
    const cfg = JSON.parse(el.dataset.config);
    const map = L.map(el, { zoomControl: true, maxBounds: [[cfg.bbox[0] - 0.1, cfg.bbox[1] - 0.1], [cfg.bbox[2] + 0.1, cfg.bbox[3] + 0.1]] })
      .setView(cfg.center, 14);
    L.tileLayer(cfg.tiles, { maxZoom: 19, attribution: cfg.attribution }).addTo(map);
    if (map.attributionControl) map.attributionControl.setPrefix('<a href="https://leafletjs.com">Leaflet</a>');
    setTimeout(() => map.invalidateSize(), 250);

    const layer = L.layerGroup().addTo(map);
    const markers = new Map();
    const hidden = new Set();

    function icon(m) {
      const div = document.createElement("div");
      div.className = `pin c-${m.c} ${m.s}${m.n >= 10 ? " big" : ""}`;
      const span = document.createElement("span");
      // Dibujo del tipo de problema (SVG armado por el servidor, no por los usuarios)
      span.innerHTML = `<svg viewBox="0 0 24 24" width="${m.n >= 10 ? 20 : 16}" height="${m.n >= 10 ? 20 : 16}">${cfg.cats[m.c] ? cfg.cats[m.c][0] : ""}</svg>`;
      div.appendChild(span);
      const size = m.n >= 10 ? 38 : 30;
      return L.divIcon({ className: "", html: div, iconSize: [size, size], iconAnchor: [size / 2, size], popupAnchor: [0, -size] });
    }

    function popup(m) {
      const box = document.createElement("div");
      const title = document.createElement("strong");
      title.textContent = cfg.cats[m.c] ? cfg.cats[m.c][1] : "Problema";
      const info = document.createElement("div");
      info.textContent = m.s === "resuelto"
        ? "Resuelto"
        : `${m.d} día${m.d === 1 ? "" : "s"} sin resolver · ${m.n} vecino${m.n === 1 ? "" : "s"}`;
      const link = document.createElement("a");
      link.href = m.u;
      link.textContent = m.s === "resuelto" ? "Ver el reporte" : "Ver y sumar mi reclamo";
      box.append(title, info, link);
      return box;
    }

    function render() {
      layer.clearLayers();
      markers.forEach((m) => {
        if (hidden.has(m.c)) return;
        L.marker([m.lat, m.lon], { icon: icon(m), title: cfg.cats[m.c] ? cfg.cats[m.c][1] : "" })
          .bindPopup(() => popup(m)).addTo(layer);
      });
    }

    let timer = null;
    async function load() {
      const b = map.getBounds();
      const bbox = [b.getSouth(), b.getWest(), b.getNorth(), b.getEast()].map((x) => x.toFixed(5)).join(",");
      try {
        const res = await fetch(`${cfg.api}?bbox=${bbox}`, { credentials: "same-origin" });
        if (!res.ok) return;
        (await res.json()).forEach((m) => markers.set(m.id, m));
        render();
      } catch { /* sin conexión: quedan los últimos marcadores */ }
    }
    map.on("moveend", () => { clearTimeout(timer); timer = setTimeout(load, 250); });
    // Filtro inicial (por ejemplo /mapa?tipo=anegada desde el aviso de lluvia).
    document.querySelectorAll('.map-legend [aria-pressed="false"]').forEach((b) => hidden.add(b.dataset.cat));
    load();

    // Puntos que se inundaron en lluvias anteriores (solo con el filtro de calles anegadas).
    (cfg.floods || []).forEach((f) => {
      L.circleMarker([f[0], f[1]], { radius: 9, color: "#1E6FD9", weight: 3, fillOpacity: 0.12, dashArray: "4 3" })
        .bindTooltip(`Se inundó antes · ${f[2]} vecino${f[2] === 1 ? "" : "s"}`)
        .addTo(map);
    });

    // Filtro por tipo
    document.querySelectorAll(".map-legend [data-cat]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const on = btn.getAttribute("aria-pressed") === "true";
        btn.setAttribute("aria-pressed", on ? "false" : "true");
        on ? hidden.add(btn.dataset.cat) : hidden.delete(btn.dataset.cat);
        render();
      });
    });

    // "Cerca mío"
    const Locate = L.Control.extend({
      onAdd() {
        const b = L.DomUtil.create("button", "btn");
        b.type = "button";
        b.textContent = "Cerca mío";
        L.DomEvent.disableClickPropagation(b);
        b.addEventListener("click", () => {
          if (!navigator.geolocation) return window.cvToast("Tu navegador no permite ubicarte.");
          navigator.geolocation.getCurrentPosition(
            (p) => map.setView([p.coords.latitude, p.coords.longitude], 16),
            () => window.cvToast("No pudimos acceder a tu ubicación. Revisá los permisos."),
            { enableHighAccuracy: true, timeout: 10000 });
        });
        return b;
      },
    });
    new Locate({ position: "topright" }).addTo(map);
  });
})();
