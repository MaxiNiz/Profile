// Cola de reportes sin conexión (IndexedDB). La usan la página y el service worker.
// Un reporte hecho sin señal se guarda con su foto y se envía cuando vuelve la conexión.
(function (g) {
  "use strict";
  const DB_NAME = "che-vecino";
  const STORE = "cola";

  function openDb() {
    return new Promise((resolve, reject) => {
      const req = indexedDB.open(DB_NAME, 1);
      req.onupgradeneeded = () => req.result.createObjectStore(STORE, { keyPath: "id", autoIncrement: true });
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    });
  }

  async function run(mode, fn) {
    const db = await openDb();
    return new Promise((resolve, reject) => {
      const tx = db.transaction(STORE, mode);
      const req = fn(tx.objectStore(STORE));
      tx.oncomplete = () => { db.close(); resolve(req ? req.result : undefined); };
      tx.onerror = () => { db.close(); reject(tx.error); };
    });
  }

  async function flushUnlocked() {
    const entries = await run("readonly", (s) => s.getAll());
    let sent = 0;
    for (const e of entries) {
      const fd = new FormData();
      Object.entries(e.fields).forEach(([k, v]) => fd.append(k, v));
      if (e.photo) fd.append("photo", e.photo, "foto.jpg");
      fd.append("force", "1"); // sin la persona presente no se puede preguntar por duplicados
      let res;
      try {
        res = await fetch(e.post, { method: "POST", body: fd, credentials: "same-origin" });
      } catch (err) {
        break; // sigue sin señal: se reintenta más tarde
      }
      if (res.status === 201 || (res.status >= 400 && res.status < 500 && res.status !== 429)) {
        // Enviado, o rechazado para siempre (fuera de zona, foto inválida): sale de la cola.
        await run("readwrite", (s) => s.delete(e.id));
        if (res.status === 201) sent++;
      } else {
        break; // 429 o error del servidor: reintentar después
      }
    }
    const left = (await run("readonly", (s) => s.count())) || 0;
    return { sent, left };
  }

  g.cvQueue = {
    add: (entry) => run("readwrite", (s) => s.add({ ...entry, created: Date.now() })),
    count: () => run("readonly", (s) => s.count()),
    // navigator.locks evita que la página y el service worker envíen el mismo reporte a la vez.
    flush: () => (g.navigator && g.navigator.locks
      ? g.navigator.locks.request("cv-cola", flushUnlocked)
      : flushUnlocked()),
  };
})(self);
