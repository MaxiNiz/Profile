// Elegir "mi zona": pin fijo al centro del mapa y un círculo con el radio elegido.
(function () {
  "use strict";
  document.addEventListener("DOMContentLoaded", () => {
    const form = document.getElementById("zone-form");
    if (!form || !window.L) return;
    const cfg = JSON.parse(form.dataset.config);
    const map = L.map("zonemap", { zoomControl: true }).setView(cfg.center, 15);
    L.tileLayer(cfg.tiles, { maxZoom: 19, attribution: cfg.attribution }).addTo(map);
    (window.cvMaps = window.cvMaps || {}).zonemap = map;
    // Si el contenedor cambia de tamaño al cargar la página, Leaflet tiene que recalcular (si no, queda en blanco).
    setTimeout(() => map.invalidateSize(), 250);
    window.addEventListener("resize", () => map.invalidateSize());
    if (map.attributionControl) map.attributionControl.setPrefix('<a href="https://leafletjs.com">Leaflet</a>');

    const lat = document.getElementById("zone-lat");
    const lon = document.getElementById("zone-lon");
    const radius = () => Number((form.querySelector('input[name="radio"]:checked') || {}).value || cfg.radius || 1000);
    const circle = L.circle(map.getCenter(), { radius: radius(), color: "#1F2226", weight: 2, fillColor: "#FFC400", fillOpacity: 0.18 }).addTo(map);

    function sync() {
      const c = map.getCenter();
      circle.setLatLng(c);
      circle.setRadius(radius());
      lat.value = c.lat.toFixed(6);
      lon.value = c.lng.toFixed(6);
    }
    function fit() { map.fitBounds(circle.getBounds(), { padding: [20, 20] }); }

    map.on("move", sync);
    setTimeout(fit, 0);
    form.querySelectorAll('input[name="radio"]').forEach((r) => r.addEventListener("change", () => { sync(); fit(); }));
    sync();

    document.getElementById("zone-locate").addEventListener("click", () => {
      if (!navigator.geolocation) return window.cvToast && window.cvToast("Tu navegador no permite ubicarte.");
      navigator.geolocation.getCurrentPosition(
        (p) => { map.setView([p.coords.latitude, p.coords.longitude], 15); sync(); },
        () => window.cvToast && window.cvToast("No pudimos acceder a tu ubicación. Mové el mapa a mano."),
        { enableHighAccuracy: true, timeout: 10000, maximumAge: 60000 });
    });
  });
})();
