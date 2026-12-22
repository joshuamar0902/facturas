// Hojas sueltas (izquierda) que se ordenan en una cuadrícula (derecha): XML -> Excel.
// Compilar: npx esbuild scripts/escena.src.js --bundle --minify --format=esm --outfile=static/escena.js
import { WebGLRenderer, Scene, OrthographicCamera, PlaneGeometry, MeshBasicMaterial, InstancedMesh, Object3D, Color } from "three";

export function iniciar(host) {
  let renderer;
  try { renderer = new WebGLRenderer({ antialias: true, alpha: true, powerPreference: "low-power" }); }
  catch (e) { return null; }
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.75));
  host.append(renderer.domElement);

  const scene = new Scene();
  const cam = new OrthographicCamera(-1, 1, 1, -1, -500, 500);
  const N = 72, COLS = 4, obj = new Object3D();
  const mesh = new InstancedMesh(new PlaneGeometry(1, 1), new MeshBasicMaterial({ transparent: true, side: 2 }), N);
  scene.add(mesh);
  const azar = (i, s) => { const v = Math.sin(i * 127.1 + s * 311.7) * 43758.5453; return v - Math.floor(v); };

  function colores() {
    const css = getComputedStyle(document.documentElement);
    const pal = ["--sky", "--mint", "--lila", "--durazno"].map((v) => new Color(css.getPropertyValue(v).trim()));
    for (let i = 0; i < N; i++) mesh.setColorAt(i, pal[i % pal.length]);
    mesh.instanceColor.needsUpdate = true;
    mesh.material.opacity = document.documentElement.dataset.theme === "dark" ? 0.35 : 0.65;
  }

  let w = 0, h = 0;
  function medir() {
    w = host.clientWidth; h = host.clientHeight;
    renderer.setSize(w, h, false);
    cam.left = -w / 2; cam.right = w / 2; cam.top = h / 2; cam.bottom = -h / 2;
    cam.updateProjectionMatrix();
  }

  let t = 0, previo = 0, raf = 0, visible = true, pausado = false;
  function dibujar() {
    const margen = Math.max((w - 800) / 2, 120);
    for (let i = 0; i < N; i++) {
      if (i < N / 2) { // sueltas
        const y = ((azar(i, 1) * h + t * (8 + azar(i, 2) * 10)) % (h + 60)) - h / 2 - 30;
        obj.position.set(-w / 2 + azar(i, 3) * margen + Math.sin(t * 0.4 + i) * 8, y, 0);
        obj.rotation.set(Math.sin(t * 0.5 + i) * 0.7, Math.cos(t * 0.35 + i) * 0.7, azar(i, 4) * 3 + t * 0.08);
        obj.scale.set(16 + azar(i, 5) * 10, 22 + azar(i, 5) * 14, 1);
      } else { // ordenadas
        const k = i - N / 2, col = k % COLS, fila = Math.floor(k / COLS);
        const cw = Math.min((margen - 50) / COLS, 58);
        obj.position.set(w / 2 - 30 - (COLS - col - 0.5) * cw, 150 - fila * 24 + Math.sin(t * 0.9 - fila * 0.45 + col * 0.3) * 4, 0);
        obj.rotation.set(Math.sin(t * 0.9 - fila * 0.45) * 0.35, 0, 0);
        obj.scale.set(cw - 6, 16, 1);
      }
      obj.updateMatrix();
      mesh.setMatrixAt(i, obj.matrix);
    }
    mesh.instanceMatrix.needsUpdate = true;
    renderer.render(scene, cam);
  }
  function cuadro(ahora) {
    t += Math.min((ahora - previo) / 1000, 0.05); previo = ahora;
    dibujar();
    raf = requestAnimationFrame(cuadro);
  }
  function sync() {
    const corre = visible && !pausado && !document.hidden;
    if (corre && !raf) { previo = performance.now(); raf = requestAnimationFrame(cuadro); }
    else if (!corre && raf) { cancelAnimationFrame(raf); raf = 0; }
  }

  medir(); colores(); dibujar();
  new ResizeObserver(() => { medir(); dibujar(); }).observe(host);
  new IntersectionObserver(([e]) => { visible = e.isIntersecting; sync(); }).observe(host);
  new MutationObserver(() => { colores(); dibujar(); }).observe(document.documentElement, { attributeFilter: ["data-theme"] });
  document.addEventListener("visibilitychange", sync);
  renderer.domElement.addEventListener("webglcontextlost", () => { pausado = true; sync(); host.hidden = true; });
  sync();
  return { pausar(v) { pausado = v; sync(); } };
}
