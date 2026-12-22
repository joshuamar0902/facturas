(() => {
  "use strict";
  const root = document.documentElement;
  const calma = matchMedia("(prefers-reduced-motion: reduce)");
  const oscuroSO = matchMedia("(prefers-color-scheme: dark)");
  const boton = document.getElementById("themeBtn");

  // ---- tema
  const guardado = () => { try { return localStorage.getItem("tema"); } catch (e) { return null; } };
  function aplicar(t) {
    root.dataset.theme = t;
    boton.setAttribute("aria-pressed", String(t === "dark"));
    document.querySelector('meta[name="theme-color"]').content = t === "dark" ? "#0f121a" : "#ffffff";
  }
  aplicar(root.dataset.theme);
  boton.addEventListener("click", () => {
    const t = root.dataset.theme === "dark" ? "light" : "dark";
    try { localStorage.setItem("tema", t); } catch (e) { /* modo privado */ }
    if (document.startViewTransition && !calma.matches) document.startViewTransition(() => aplicar(t));
    else aplicar(t);
  });
  oscuroSO.addEventListener("change", (e) => { if (!guardado()) aplicar(e.matches ? "dark" : "light"); });

  if (calma.matches) return;

  // ---- revelado al hacer scroll (solo lo que está fuera de pantalla; sin JS todo se ve)
  const io = new IntersectionObserver((entradas) => {
    entradas.filter((e) => e.isIntersecting).forEach((e, i) => {
      e.target.style.transitionDelay = `${Math.min(i * 50, 250)}ms`;
      e.target.classList.add("in");
      e.target.addEventListener("transitionend", function fin(ev) {
        if (ev.target !== this || ev.propertyName !== "opacity") return;
        this.classList.remove("reveal", "in"); this.style.transitionDelay = "";
        this.removeEventListener("transitionend", fin);
      });
      io.unobserve(e.target);
    });
  }, { rootMargin: "0px 0px -8% 0px" });
  document.querySelectorAll(".section-title, .section-sub, .steps li, .tile, .sheet-preview, .plan, .faq, .cta, .guide-list li")
    .forEach((n) => { if (n.getBoundingClientRect().top > innerHeight) { n.classList.add("reveal"); io.observe(n); } });

  // ---- KPIs: cuentan hasta el valor real
  const kpis = document.getElementById("kpis");
  if (kpis) {
    const mxn = new Intl.NumberFormat("es-MX", { style: "currency", currency: "MXN" });
    new MutationObserver(() => {
      kpis.querySelectorAll(".k-value").forEach((n) => {
        const final = n.textContent, meta = Number(final.replace(/[^0-9.-]/g, ""));
        if (!Number.isFinite(meta)) return;
        const inicio = performance.now();
        const paso = (ahora) => {
          const p = Math.min((ahora - inicio) / 700, 1);
          n.textContent = p < 1 ? mxn.format(meta * (1 - Math.pow(1 - p, 3))) : final;
          if (p < 1) requestAnimationFrame(paso);
        };
        requestAnimationFrame(paso);
      });
    }).observe(kpis, { childList: true });
  }

  // ---- escena 3D: solo pantallas anchas, cuando el navegador está libre
  const host = document.getElementById("escena");
  if (!host || !matchMedia("(min-width: 1100px)").matches || navigator.connection?.saveData) return;
  const ocio = window.requestIdleCallback || ((f) => setTimeout(f, 300));
  ocio(async () => {
    try {
      const escena = (await import("/static/escena.js?v=5")).iniciar(host);
      if (!escena) return;
      host.classList.add("lista");
      const pausa = document.getElementById("pausa");
      pausa.hidden = false;
      pausa.addEventListener("click", () => {
        const v = pausa.getAttribute("aria-pressed") !== "true";
        pausa.setAttribute("aria-pressed", String(v));
        pausa.textContent = v ? "Reanudar animación" : "Pausar animación";
        escena.pausar(v);
      });
    } catch (e) { /* el fondo es decorativo */ }
  });
})();
