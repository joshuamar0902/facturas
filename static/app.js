(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
  const CONFIG = JSON.parse($("config").textContent);
  const money = new Intl.NumberFormat("es-MX", { style: "currency", currency: "MXN" });
  const num = new Intl.NumberFormat("es-MX");
  const KEY_STORE = "cfdi_key";
  const PRICE = { pro: CONFIG.plans.pro.precio, despacho: CONFIG.plans.despacho.precio };

  let apiKey = "";
  try { apiKey = localStorage.getItem(KEY_STORE) || ""; } catch (e) {}
  let plan = { plan: "gratis", zip: false, por_envio: CONFIG.plans.gratis.por_envio, anuncios: true, usuario: null };
  let files = [];
  let downloadUrl = null;

  const headers = () => (apiKey ? { "X-API-Key": apiKey } : {});
  const el = (tag, props = {}, children = []) => {
    const n = Object.assign(document.createElement(tag), props);
    children.forEach((c) => n.append(c));
    return n;
  };
  const fmtSize = (b) => (b < 1024 ? `${b} B` : b < 1048576 ? `${(b / 1024).toFixed(0)} KB` : `${(b / 1048576).toFixed(1)} MB`);
  const planName = (p) => ({ gratis: "Gratis", pro: "Pro", despacho: "Despacho" }[p] || p);
  const initials = (u) => ((u.nombre || u.email || "?").trim().split(/\s+/).slice(0, 2).map((w) => w[0]).join("") || "?");
  const fmtDate = (iso) => new Date(`${iso.slice(0, 10)}T12:00:00`).toLocaleDateString("es-MX", { day: "numeric", month: "long", year: "numeric" });

  function toast(msg, type = "", link) {
    const t = el("div", { className: `toast ${type}`, textContent: msg });
    if (link) { t.append(" · "); t.append(el("a", { href: link.href, textContent: link.text })); }
    $("toasts").append(t);
    setTimeout(() => t.remove(), 6500);
  }

  async function api(path, body, method = "POST") {
    const r = await fetch(path, {
      method, credentials: "same-origin",
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
    let data = {};
    try { data = await r.json(); } catch (e) {}
    if (!r.ok) {
      const d = data.detail;
      const msg = typeof d === "string" ? d : Array.isArray(d) ? "Revisa los datos del formulario." : "Algo salió mal. Intenta de nuevo.";
      throw Object.assign(new Error(msg), { status: r.status });
    }
    return data;
  }

  // Link de pago: con Stripe Payment Links prellenamos el correo de la cuenta.
  function payUrl(p, email) {
    const base = p === "despacho" ? CONFIG.payDespacho : CONFIG.payPro;
    if (!email || !/^https:\/\/[^/]*stripe\.com\//.test(base)) return base;
    const u = new URL(base);
    u.searchParams.set("prefilled_email", email);
    return u.toString();
  }

  // ------------------------------------------------------------ header: plan, sesión, menús
  async function loadPlan() {
    try {
      const r = await fetch("/api/plan", { headers: headers(), credentials: "same-origin" });
      plan = await r.json();
    } catch (e) { return; }
    const u = plan.usuario;
    const badge = $("planBadge");
    $("planLbl").textContent = `${planName(plan.plan)} · ${num.format(plan.usados_hoy)}/${num.format(plan.limite_diario)} hoy`;
    const pct = Math.min(100, (plan.usados_hoy / Math.max(plan.limite_diario, 1)) * 100);
    $("planMeter").style.width = `${pct}%`;
    $("planMeter").classList.toggle("hot", pct >= 80);
    badge.classList.toggle("pro", plan.plan !== "gratis");
    badge.href = u ? "/cuenta" : "/#precios";

    $$("[data-auth=out]").forEach((n) => { n.hidden = !!u; });
    $$("[data-auth=in]").forEach((n) => { n.hidden = !u; });
    if (u) {
      $("userAvatar").textContent = initials(u);
      $("userName").textContent = u.nombre || "Mi cuenta";
      $("userEmail").textContent = u.email;
    }

    // Precios: marca el plan actual y arma los botones
    $$(".plan[data-plan]").forEach((card) => card.classList.toggle("current", card.dataset.plan === plan.plan && (!!u || !!apiKey || plan.plan === "gratis")));
    $$("[data-plan-btn]").forEach((btn) => {
      const p = btn.dataset.planBtn;
      if (!btn.dataset.label) btn.dataset.label = btn.textContent;
      if (p === plan.plan) {
        btn.textContent = "Tu plan actual";
        btn.href = u ? "/cuenta" : "#convertir";
      } else {
        btn.textContent = btn.dataset.label;
        btn.href = u ? payUrl(p, u.email) : `/registro?plan=${p}`;
      }
    });

    if ($("limite")) {
      $("limite").textContent = plan.plan === "gratis"
        ? `Gratis: hasta ${num.format(plan.limite_diario)} XML al día`
        : `${planName(plan.plan)}: XML o ZIP, hasta ${num.format(plan.limite_diario)} al día`;
    }
    $$(".publicidad").forEach((ad) => { ad.hidden = !plan.anuncios; });
    if (plan.anuncios && CONFIG.ads) {
      $$("ins.adsbygoogle:not([data-adsbygoogle-status])").forEach(() => {
        try { (window.adsbygoogle = window.adsbygoogle || []).push({}); } catch (e) {}
      });
    }
    if (typeof renderChips === "function") renderChips();
    return plan;
  }

  // Menú de usuario
  const userBtn = $("userBtn"), userMenu = $("userMenu");
  const closeMenu = () => { userMenu.hidden = true; userBtn.setAttribute("aria-expanded", "false"); };
  userBtn.addEventListener("click", (e) => {
    e.stopPropagation();
    const open = userMenu.hidden;
    userMenu.hidden = !open;
    userBtn.setAttribute("aria-expanded", String(open));
  });
  document.addEventListener("click", (e) => { if (!userMenu.hidden && !userMenu.contains(e.target)) closeMenu(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") { closeMenu(); closeNav(); } });

  // Menú móvil
  const burger = $("burger"), nav = $("nav");
  const closeNav = () => { nav.classList.remove("open"); burger.setAttribute("aria-expanded", "false"); };
  burger.addEventListener("click", () => {
    const open = !nav.classList.contains("open");
    nav.classList.toggle("open", open);
    burger.setAttribute("aria-expanded", String(open));
  });
  $$("a", nav).forEach((a) => a.addEventListener("click", closeNav));

  // Cerrar sesión
  $$("[data-logout]").forEach((b) => b.addEventListener("click", async () => {
    try { await api("/api/cuenta/salir"); } catch (e) {}
    apiKey = "";
    try { localStorage.removeItem(KEY_STORE); } catch (e) {}
    location.href = "/?adios=1";
  }));
  if (new URLSearchParams(location.search).has("adios")) {
    toast("Cerraste sesión. ¡Hasta pronto!");
    history.replaceState(null, "", location.pathname + location.hash);
  }

  // Llave de acceso (llaves enviadas por correo / variables de entorno)
  const dlg = $("keyDialog");
  const openKey = () => {
    $("keyInput").value = apiKey;
    $("keyMsg").textContent = apiKey ? `Llave activa: plan ${planName(plan.plan)}.` : "";
    dlg.showModal();
  };
  if ($("openKey")) $("openKey").addEventListener("click", openKey);
  $("keyCancel").addEventListener("click", () => dlg.close());
  $("keyClear").addEventListener("click", async () => {
    apiKey = "";
    try { localStorage.removeItem(KEY_STORE); } catch (e) {}
    await loadPlan();
    dlg.close();
    toast("Llave quitada.");
  });
  $("keyForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    apiKey = $("keyInput").value.trim();
    const p = await loadPlan();
    if (apiKey && p && !p.llave_valida) {
      $("keyMsg").textContent = "Esa llave no es válida. Revisa que esté completa.";
      return;
    }
    try { apiKey ? localStorage.setItem(KEY_STORE, apiKey) : localStorage.removeItem(KEY_STORE); } catch (err) {}
    dlg.close();
    if (apiKey) { toast(`¡Listo! Plan ${planName(p.plan)} activado.`, "ok"); setTimeout(() => { location.href = "/#convertir"; }, 700); }
  });

  // ------------------------------------------------------------ formularios de cuenta
  $$(".pw-toggle").forEach((b) => b.addEventListener("click", () => {
    const input = b.previousElementSibling;
    const show = input.type === "password";
    input.type = show ? "text" : "password";
    b.textContent = show ? "Ocultar" : "Ver";
    b.setAttribute("aria-label", show ? "Ocultar contraseña" : "Mostrar contraseña");
  }));

  function bindForm(form, handler) {
    if (!form) return;
    const msg = form.querySelector(".form-msg");
    const btn = form.querySelector("[type=submit]");
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      msg.textContent = ""; msg.className = "form-msg";
      const bad = [...form.elements].find((i) => i.willValidate && !i.checkValidity());
      if (bad) {
        msg.textContent = bad.type === "email" ? "Escribe un correo válido."
          : bad.type === "checkbox" ? "Debes aceptar los términos para continuar."
          : bad.minLength > 0 && bad.value ? `Mínimo ${bad.minLength} caracteres.` : "Completa los campos marcados.";
        bad.focus();
        return;
      }
      btn.classList.add("loading");
      try {
        await handler(Object.fromEntries(new FormData(form)), msg);
      } catch (err) {
        msg.textContent = err.message;
      } finally {
        btn.classList.remove("loading");
      }
    });
  }

  const params = new URLSearchParams(location.search);
  const wantedPlan = ["pro", "despacho"].includes(params.get("plan")) ? params.get("plan") : "";
  const safeNext = (n) => (n && n.startsWith("/") && !n.startsWith("//") ? n : "");

  bindForm($("loginForm"), async (d) => {
    await api("/api/cuenta/entrar", { email: d.email, password: d.password });
    location.href = safeNext(params.get("next")) || (wantedPlan ? `/cuenta?plan=${wantedPlan}` : "/cuenta");
  });

  const signup = $("signupForm");
  if (signup) {
    if (wantedPlan) {
      $("planPick").hidden = false;
      $("planPickName").textContent = `${planName(wantedPlan)} · $${PRICE[wantedPlan]} MXN/mes`;
      $("regEyebrow").textContent = `Plan ${planName(wantedPlan)}`;
      $$(".auth-switch a, .field-row a").forEach((a) => { if (a.getAttribute("href") === "/entrar") a.href = `/entrar?plan=${wantedPlan}`; });
    }
    const pw = signup.elements.password, bar = signup.querySelector(".strength i");
    pw.addEventListener("input", () => {
      const v = pw.value;
      const score = (v.length >= 8) + (v.length >= 12) + /[A-Z]/.test(v) + /[0-9]/.test(v) + /[^A-Za-z0-9]/.test(v);
      bar.style.width = `${v ? Math.max(score, 1) * 20 : 0}%`;
      bar.style.background = score <= 2 ? "var(--danger)" : score === 3 ? "var(--warn)" : "var(--ok-2)";
    });
    bindForm(signup, async (d) => {
      await api("/api/cuenta/registro", { email: d.email, password: d.password, nombre: d.nombre || "" });
      location.href = wantedPlan ? `/cuenta?plan=${wantedPlan}&nueva=1` : "/cuenta?nueva=1";
    });
  }
  if ($("loginForm") && wantedPlan) {
    $$(".auth-switch a").forEach((a) => { a.href = `/registro?plan=${wantedPlan}`; });
  }

  // ------------------------------------------------------------ mi cuenta
  async function loadAccount() {
    let c;
    try {
      c = await api("/api/cuenta", null, "GET");
    } catch (e) {
      if (e.status === 401) { location.replace(`/entrar?next=${encodeURIComponent(location.pathname + location.search)}`); return; }
      $("accLoading").textContent = "No se pudo cargar tu cuenta. Recarga la página.";
      return;
    }
    $("accLoading").hidden = true;
    $("accBody").hidden = false;
    const first = (c.nombre || "").split(/\s+/)[0];
    $("accTitle").textContent = params.has("nueva") ? `¡Bienvenido${first ? `, ${first}` : ""}!` : `Hola${first ? `, ${first}` : ""}`;
    $("accEmail").textContent = c.email;
    $("accAvatar").textContent = initials(c);

    const paid = c.plan !== "gratis";
    $("accPlanPill").textContent = `Plan ${planName(c.plan)}`;
    $("accPlanPill").classList.toggle("pro", paid);
    $("accPlanUntil").textContent = paid
      ? (c.plan_hasta ? `Vigente hasta el ${fmtDate(c.plan_hasta)}.` : "Plan activo.")
      : (c.plan_contratado !== "gratis" && c.plan_hasta ? `Tu plan ${planName(c.plan_contratado)} venció el ${fmtDate(c.plan_hasta)}.` : "Estás en el plan Gratis.");
    $("accUsage").textContent = `${num.format(c.usados_hoy)} / ${num.format(c.limite_diario)}`;
    const pct = Math.min(100, (c.usados_hoy / Math.max(c.limite_diario, 1)) * 100);
    requestAnimationFrame(() => { $("accUsageBar").style.width = `${pct}%`; });
    $("accUsageBar").classList.toggle("hot", pct >= 80);

    const feats = [
      [`${num.format(c.limite_diario)} XML al día`, true],
      [`Hasta ${num.format(c.por_envio)} XML por envío`, true],
      ["Subir ZIP con todo el mes", c.zip],
      ["Hojas de Conceptos y resúmenes", paid],
      ["Sin anuncios", paid],
      ["Llave de API", paid],
    ];
    $("accFeats").replaceChildren(...feats.map(([t, ok]) => el("li", { className: ok ? "" : "no", textContent: t })));

    $$("[data-plan-btn]", $("accUpgrade")).forEach((b) => {
      const p = b.dataset.planBtn;
      b.hidden = p === c.plan || (c.plan === "despacho");
      b.href = payUrl(p, c.email);
    });
    $("accUpgrade").hidden = c.plan === "despacho";

    // Llegó desde "Quiero Pro / Despacho"
    if (wantedPlan && wantedPlan !== c.plan) {
      $("payNotice").hidden = false;
      $("payPlanName").textContent = `${planName(wantedPlan)} ($${PRICE[wantedPlan]} MXN/mes)`;
      $("payBtn").href = payUrl(wantedPlan, c.email);
    }

    $("keyValue").textContent = c.llave_hint || "Sin llave todavía";
    $("keyGen").textContent = c.llave_hint ? "Generar una nueva (reemplaza la anterior)" : "Generar llave";
    $("keyGen").disabled = !paid;
    if (!paid) $("keyValue").textContent = "Disponible en Pro y Despacho";
    $("accSince").textContent = c.creado ? `Cliente desde el ${fmtDate(c.creado)}.` : "";
  }

  if ($("account")) {
    loadAccount();
    $("keyGen").addEventListener("click", async () => {
      if ($("keyValue").textContent.includes("…") && !confirm("La llave anterior dejará de funcionar. ¿Generar una nueva?")) return;
      $("keyGen").classList.add("loading");
      try {
        const d = await api("/api/cuenta/llave");
        $("keyValue").textContent = d.llave;
        $("keyBox").classList.add("fresh");
        $("keyWarn").hidden = false;
        $("keyCopy").hidden = false;
        $("keyGen").textContent = "Generar una nueva (reemplaza la anterior)";
      } catch (e) { toast(e.message, "err"); }
      $("keyGen").classList.remove("loading");
    });
    $("keyCopy").addEventListener("click", async () => {
      try { await navigator.clipboard.writeText($("keyValue").textContent); toast("Llave copiada.", "ok"); }
      catch (e) { toast("No se pudo copiar: selecciónala y cópiala a mano.", "err"); }
    });
    bindForm($("pwForm"), async (d, msg) => {
      await api("/api/cuenta/password", d);
      $("pwForm").reset();
      msg.className = "form-msg ok";
      msg.textContent = "Contraseña cambiada. Cerramos tus otras sesiones.";
    });
  }

  // ------------------------------------------------------------ convertidor
  const drop = $("drop");
  loadPlan();
  if (!drop) return;
  const fileInput = $("file");

  function addFiles(list) {
    const known = new Set(files.map((f) => f.name + f.size));
    let skipped = 0;
    [...list].forEach((f) => {
      if (!/\.(xml|zip)$/i.test(f.name)) { skipped++; return; }
      if (!known.has(f.name + f.size)) { files.push(f); known.add(f.name + f.size); }
    });
    if (skipped) toast(`${skipped} archivo(s) ignorado(s): solo se aceptan .xml y .zip`);
    renderChips();
  }

  function renderChips() {
    if (!$("chips")) return;
    const chips = $("chips");
    chips.replaceChildren();
    const MAX_CHIPS = 60;
    files.slice(0, MAX_CHIPS).forEach((f, i) => {
      const isZip = /\.zip$/i.test(f.name);
      const bad = isZip && !plan.zip;
      const rm = el("button", { type: "button", textContent: "×", title: "Quitar", ariaLabel: `Quitar ${f.name}` });
      rm.addEventListener("click", () => { files.splice(i, 1); renderChips(); });
      chips.append(el("li", { className: `chip${isZip ? " zip" : ""}${bad ? " bad" : ""}`, title: bad ? "Subir ZIP es función Pro" : f.name }, [
        el("b", { className: "ext", textContent: isZip ? "ZIP" : "XML" }),
        el("span", { textContent: f.name }),
        rm,
      ]));
    });
    if (files.length > MAX_CHIPS) chips.append(el("li", { className: "chip", textContent: `+${num.format(files.length - MAX_CHIPS)} más` }));
    const total = files.reduce((s, f) => s + f.size, 0);
    $("fileArea").hidden = !files.length;
    $("fileCount").textContent = `${num.format(files.length)} archivo${files.length === 1 ? "" : "s"}`;
    $("fileSize").textContent = files.length ? fmtSize(total) : "";
    $("go").disabled = !files.length;
  }

  drop.addEventListener("click", () => fileInput.click());
  drop.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fileInput.click(); } });
  $("addMore").addEventListener("click", () => fileInput.click());
  $("clearFiles").addEventListener("click", () => { files = []; renderChips(); });
  fileInput.addEventListener("change", () => { addFiles(fileInput.files); fileInput.value = ""; });
  ["dragenter", "dragover"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", (e) => addFiles(e.dataTransfer.files));
  // Soltar en cualquier parte de la página no debe abrir el XML en el navegador.
  window.addEventListener("dragover", (e) => e.preventDefault());
  window.addEventListener("drop", (e) => { e.preventDefault(); if (!drop.contains(e.target)) addFiles(e.dataTransfer.files); });

  $("demo").addEventListener("click", async () => {
    const names = ["ingreso-honorarios.xml", "ingreso-dolares.xml", "nota-credito.xml"];
    try {
      const demo = await Promise.all(names.map(async (n) => {
        const r = await fetch(`/static/ejemplos/${n}`);
        return new File([await r.blob()], n, { type: "text/xml" });
      }));
      addFiles(demo);
      convert();
    } catch (e) { toast("No se pudieron cargar los ejemplos.", "err"); }
  });

  function setBusy(busy, txt = "") {
    $("go").disabled = busy || !files.length;
    $("demo").disabled = busy;
    $("progress").hidden = !busy;
    $("progressTxt").textContent = txt;
  }

  function convert() {
    if (!files.length) return;
    const fd = new FormData();
    files.forEach((f) => fd.append("archivos", f, f.name));
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/convertir");
    Object.entries(headers()).forEach(([k, v]) => xhr.setRequestHeader(k, v));
    xhr.responseType = "json";
    xhr.upload.onprogress = (e) => {
      if (!e.lengthComputable) return;
      const pct = Math.round((e.loaded / e.total) * 100);
      $("progressFill").style.width = `${Math.max(pct * 0.85, 4)}%`;
      $("progressTxt").textContent = pct < 100 ? `Subiendo… ${pct}%` : "Leyendo facturas y armando tu Excel…";
    };
    xhr.onload = () => {
      $("progressFill").style.width = "100%";
      setTimeout(() => setBusy(false), 250);
      const data = xhr.response || {};
      if (xhr.status !== 200) {
        const msg = (typeof data.detail === "string" && data.detail) || "No se pudo convertir.";
        const upsell = [402, 429].includes(xhr.status) ? { href: "#precios", text: "Ver planes" } : null;
        toast(msg, "err", upsell);
        if (data.errores && data.errores.length) showErrors(data.errores, data.errores.length);
        return;
      }
      showResults(data);
      files = [];
      renderChips();
      loadPlan();
    };
    xhr.onerror = () => { setBusy(false); toast("Error de conexión. Intenta de nuevo.", "err"); };
    setBusy(true, "Subiendo…");
    $("progressFill").style.width = "4%";
    xhr.send(fd);
  }
  $("go").addEventListener("click", convert);

  // ------------------------------------------------------------ resultados
  function b64ToBlob(b64) {
    const bin = atob(b64);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return new Blob([bytes], { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" });
  }

  function kpi(label, value, note, hero) {
    return el("div", { className: `kpi${hero ? " hero-kpi" : ""}` }, [
      el("div", { className: "k-label", textContent: label }),
      el("div", { className: "k-value", textContent: value }),
      el("div", { className: "k-note", textContent: note || " " }),
    ]);
  }

  function showErrors(list, total) {
    $("errBox").hidden = !list.length;
    $("errTitle").textContent = `${num.format(total)} archivo${total === 1 ? "" : "s"} omitido${total === 1 ? "" : "s"}`;
    $("errList").replaceChildren(...list.map((e) => el("li", { textContent: e })));
    if (total > list.length) $("errList").append(el("li", { textContent: `…y ${num.format(total - list.length)} más` }));
  }

  function showResults(d) {
    const r = d.resumen;
    if (downloadUrl) URL.revokeObjectURL(downloadUrl);
    downloadUrl = URL.createObjectURL(b64ToBlob(d.excel_b64));
    const a = $("download");
    a.href = downloadUrl;
    a.download = d.nombre;
    a.click(); // descarga automática; el botón queda para volver a bajarlo

    $("resTitle").textContent = `${num.format(r.facturas)} factura${r.facturas === 1 ? "" : "s"} convertida${r.facturas === 1 ? "" : "s"}`;
    const periodo = r.desde ? (r.desde === r.hasta ? `del ${r.desde}` : `del ${r.desde} al ${r.hasta}`) : "";
    $("resSub").textContent = [periodo, `${num.format(r.conceptos)} conceptos`, r.monedas.length ? `Monedas: ${r.monedas.join(", ")}` : ""]
      .filter(Boolean).join(" · ");

    $("kpis").replaceChildren(
      kpi("Total neto", money.format(r.neto), "Ingresos − notas de crédito, en MXN", true),
      kpi("Subtotal", money.format(r.subtotal), "Antes de impuestos"),
      kpi("IVA trasladado", money.format(r.iva_trasladado)),
      kpi("IVA retenido", money.format(r.iva_retenido)),
      kpi("ISR retenido", money.format(r.isr_retenido)),
    );

    const max = Math.max(...r.top_emisores.map((e) => Math.abs(e.total)), 1);
    $("bars").replaceChildren(...r.top_emisores.map((e) => {
      const fill = el("div", { className: "bar-fill" });
      fill.style.width = `${(Math.abs(e.total) / max) * 100}%`;
      const row = el("li", { className: "bar-row", title: `${e.nombre} (${e.rfc})\n${money.format(e.total)} en ${e.facturas} factura(s)` }, [
        el("span", { className: "bar-name", textContent: e.nombre }),
        el("span", { className: "bar-val", textContent: money.format(e.total) }),
        el("div", { className: "bar-track" }, [fill]),
        el("span", { className: "bar-sub", textContent: `${e.rfc} · ${num.format(e.facturas)} factura${e.facturas === 1 ? "" : "s"}` }),
      ]);
      return row;
    }));

    $("tipos").replaceChildren(...Object.entries(r.por_tipo).sort((x, y) => y[1] - x[1])
      .map(([t, n]) => el("li", {}, [el("b", { textContent: num.format(n) }), ` ${t}`])));

    const all = [["facturas", "Facturas"], ["conceptos", "Conceptos"], ["resumen", "Por RFC emisor"], ["resumen", "Por mes"], ["resumen", "Por tipo"]];
    $("sheets").replaceChildren(...all.map(([k, label]) => {
      const has = d.hojas.includes(k);
      return el("li", { className: has ? "" : "locked", textContent: has ? `✓ ${label}` : `🔒 ${label}` });
    }));

    showErrors(d.errores, d.total_errores);
    $("upsell").hidden = d.plan !== "gratis";
    if (d.plan === "gratis" && r.conceptos) {
      $("upsellTxt").textContent = `Tu Excel Pro incluiría ${num.format(r.conceptos)} conceptos detallados, resumen por proveedor, por mes y por tipo. Además: sube un ZIP con todo el mes y sin anuncios.`;
    }
    $("results").hidden = false;
    $("results").scrollIntoView({ behavior: "smooth", block: "start" });
    toast("¡Tu Excel se está descargando!", "ok");
  }

})();
