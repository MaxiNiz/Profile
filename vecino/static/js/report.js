// Formulario de reporte: foto comprimida en el celular, ubicación con pin central, duplicados y cola sin conexión.
(function () {
  "use strict";
  const MAX_SIDE = 1600;

  document.addEventListener("DOMContentLoaded", () => {
    const form = document.getElementById("report-form");
    if (!form || !window.L) return;
    const cfg = JSON.parse(form.dataset.config);
    const errorBox = document.getElementById("form-error");
    const submitBtn = document.getElementById("submit");
    const dupsBox = document.getElementById("dups");
    let photoBlob = null;

    // ---------------------------------------------------------- Mapa con pin fijo al centro
    const map = L.map("pickmap", { zoomControl: true }).setView(cfg.center, 15);
    L.tileLayer(cfg.tiles, { maxZoom: 19, attribution: cfg.attribution }).addTo(map);
    (window.cvMaps = window.cvMaps || {}).pickmap = map;
    // Si el contenedor cambia de tamaño al cargar la página, Leaflet tiene que recalcular (si no, queda en blanco).
    setTimeout(() => map.invalidateSize(), 250);
    window.addEventListener("resize", () => map.invalidateSize());
    if (map.attributionControl) map.attributionControl.setPrefix('<a href="https://leafletjs.com">Leaflet</a>');

    function locate(silent) {
      if (!navigator.geolocation) return silent || window.cvToast("Tu navegador no permite ubicarte.");
      navigator.geolocation.getCurrentPosition(
        (p) => map.setView([p.coords.latitude, p.coords.longitude], 18),
        () => silent || window.cvToast("No pudimos acceder a tu ubicación. Mové el mapa a mano."),
        { enableHighAccuracy: true, timeout: 10000, maximumAge: 60000 });
    }
    document.getElementById("locate").addEventListener("click", () => locate(false));
    // Si ya dio permiso antes, se ubica solo (sin mostrar el cartel de permiso al entrar).
    if (navigator.permissions) {
      navigator.permissions.query({ name: "geolocation" }).then((st) => { if (st.state === "granted") locate(true); }).catch(() => {});
    }

    // ---------------------------------------------------------- Foto: se achica y se re-codifica en el celular
    const input = document.getElementById("photo-input");
    const preview = document.getElementById("photo-preview");
    const drop = document.getElementById("photo-drop");
    const removeBtn = document.getElementById("photo-remove");

    async function compress(file) {
      let source;
      try {
        source = await createImageBitmap(file, { imageOrientation: "from-image" });
      } catch {
        source = await new Promise((res, rej) => {
          const img = new Image();
          img.onload = () => res(img);
          img.onerror = rej;
          img.src = URL.createObjectURL(file);
        });
      }
      const w = source.width, h = source.height;
      const scale = Math.min(1, MAX_SIDE / Math.max(w, h));
      const canvas = document.createElement("canvas");
      canvas.width = Math.round(w * scale);
      canvas.height = Math.round(h * scale);
      canvas.getContext("2d").drawImage(source, 0, 0, canvas.width, canvas.height);
      // Re-dibujar en un canvas descarta el EXIF (incluido el GPS) antes de que la foto salga del celular.
      return new Promise((res) => canvas.toBlob(res, "image/jpeg", 0.8));
    }

    input.addEventListener("change", async () => {
      const file = input.files && input.files[0];
      if (!file) return;
      try {
        photoBlob = await compress(file);
      } catch {
        photoBlob = null;
        return window.cvToast("No pudimos leer esa foto. Probá con otra.");
      }
      preview.src = URL.createObjectURL(photoBlob);
      preview.hidden = false;
      removeBtn.hidden = false;
      drop.hidden = true;
    });
    removeBtn.addEventListener("click", () => {
      photoBlob = null;
      input.value = "";
      preview.hidden = true;
      removeBtn.hidden = true;
      drop.hidden = false;
    });

    // ---------------------------------------------------------- Envío
    function showError(msg) {
      errorBox.textContent = msg;
      errorBox.hidden = !msg;
      if (msg) errorBox.scrollIntoView({ behavior: "smooth", block: "center" });
    }

    function fields() {
      const c = map.getCenter();
      return {
        category: (form.querySelector("input[name=category]:checked") || {}).value || "",
        lat: c.lat.toFixed(6),
        lon: c.lng.toFixed(6),
        address: form.address.value.trim(),
        description: form.description.value.trim(),
      };
    }

    function inZone(f) {
      const [s, w, n, e] = cfg.bbox;
      return f.lat >= s && f.lat <= n && f.lon >= w && f.lon <= e;
    }

    async function queueAndLeave(f) {
      await window.cvQueue.add({ post: cfg.post, fields: f, photo: photoBlob });
      try {
        const reg = await navigator.serviceWorker.ready;
        if (reg.sync) await reg.sync.register("cv-cola");
      } catch { /* sin Background Sync: se envía al volver a abrir la app */ }
      location.href = `${cfg.root}/?encolado=1`;
    }

    async function send(force) {
      const f = fields();
      showError("");
      if (!f.category) return showError("Elegí qué tipo de problema es.");
      if (!inZone(f)) return showError("Ese punto está fuera de la zona habilitada. Mové el mapa hasta el problema.");
      if (!navigator.onLine && window.cvQueue) return queueAndLeave(f);

      const fd = new FormData();
      Object.entries(f).forEach(([k, v]) => fd.append(k, v));
      if (photoBlob) fd.append("photo", photoBlob, "foto.jpg");
      if (force) fd.append("force", "1");

      submitBtn.disabled = true;
      submitBtn.textContent = "Enviando…";
      let res;
      try {
        res = await fetch(cfg.post, { method: "POST", body: fd, credentials: "same-origin", headers: { Accept: "application/json" } });
      } catch {
        if (window.cvQueue) return queueAndLeave(f);
        submitBtn.disabled = false; submitBtn.textContent = "Enviar reporte";
        return showError("Sin conexión. Probá de nuevo cuando haya señal.");
      }
      submitBtn.disabled = false;
      submitBtn.textContent = "Enviar reporte";
      let data = {};
      try { data = await res.json(); } catch { /* respuesta vacía */ }
      if (res.status === 201) { location.href = `${data.url}?nuevo=1`; return; }
      if (res.ok && data.duplicates) return showDuplicates(data.duplicates);
      showError(data.error || "No pudimos enviar el reporte. Probá de nuevo.");
    }

    function showDuplicates(list) {
      dupsBox.replaceChildren();
      const h = document.createElement("h2");
      h.textContent = list.length === 1 ? "¿Es este? Ya está reportado" : "¿Es alguno de estos? Ya están reportados";
      const p = document.createElement("p");
      p.textContent = "Si es el mismo, sumá tu reclamo: así suma presión en vez de repetirse.";
      dupsBox.append(h, p);
      list.forEach((d) => {
        const row = document.createElement("div");
        row.className = "dup";
        if (d.photo) {
          const img = document.createElement("img");
          img.src = d.photo; img.alt = "";
          row.appendChild(img);
        } else {
          const ph = document.createElement("div"); ph.className = "noimg"; row.appendChild(ph);
        }
        const info = document.createElement("div");
        const t = document.createElement("strong");
        t.textContent = `A ${d.dist} m · ${d.n} vecino${d.n === 1 ? "" : "s"} · ${d.d} día${d.d === 1 ? "" : "s"}`;
        const addr = document.createElement("div");
        addr.className = "small muted";
        addr.textContent = d.address || "";
        const btn = document.createElement("button");
        btn.type = "button"; btn.className = "btn vial"; btn.textContent = "Es este: sumar mi reclamo";
        btn.addEventListener("click", async () => {
          btn.disabled = true;
          try {
            await fetch(`${cfg.root}/r/${d.id}/metoo`, { method: "POST", credentials: "same-origin", headers: { Accept: "application/json" } });
          } catch { /* igual lo llevamos al reporte */ }
          location.href = d.u;
        });
        info.append(t, addr, btn);
        row.appendChild(info);
        dupsBox.appendChild(row);
      });
      const other = document.createElement("button");
      other.type = "button"; other.className = "btn block"; other.textContent = "No, es otro problema: enviar igual";
      other.addEventListener("click", () => send(true));
      dupsBox.appendChild(other);
      dupsBox.hidden = false;
      dupsBox.scrollIntoView({ behavior: "smooth", block: "start" });
    }

    form.addEventListener("submit", (e) => { e.preventDefault(); send(false); });
  });
})();
