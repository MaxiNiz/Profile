// Mapa chico de la ficha de un reporte: solo muestra dónde es.
(function () {
  "use strict";
  document.addEventListener("DOMContentLoaded", () => {
    const el = document.getElementById("minimap");
    if (!el || !window.L) return;
    const cfg = JSON.parse(el.dataset.config);
    const map = L.map(el, { zoomControl: false, dragging: false, scrollWheelZoom: false, doubleClickZoom: false,
      touchZoom: false, boxZoom: false, keyboard: false }).setView(cfg.point, 17);
    L.tileLayer(cfg.tiles, { maxZoom: 19, attribution: cfg.attribution }).addTo(map);
    if (map.attributionControl) map.attributionControl.setPrefix('<a href="https://leafletjs.com">Leaflet</a>');
    setTimeout(() => map.invalidateSize(), 250);
    const div = document.createElement("div");
    div.className = `pin big c-${cfg.c}`;
    const span = document.createElement("span");
    span.innerHTML = `<svg viewBox="0 0 24 24" width="20" height="20">${cfg.svg || ""}</svg>`;
    div.appendChild(span);
    L.marker(cfg.point, { icon: L.divIcon({ className: "", html: div, iconSize: [38, 38], iconAnchor: [19, 38] }) }).addTo(map);
  });
})();
