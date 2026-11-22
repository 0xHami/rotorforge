<script setup lang="ts">
// The 3D visual (WEB-008): every component of the scene from /visual.json as a box, cylinder or disc at its
// real size and position (mm), orbit and zoom, a legend, and labels laid out as callouts: the labelled objects
// are projected through the camera, then the labels are stacked in a left and a right column (one on the right on a
// narrow stage) at a fixed pitch with leader lines to their anchors, so no two label boxes ever overlap. The camera
// frames the whole aircraft in the space between the columns (WEB-028), so no label covers it in the opening view.
// Labels are DOM elements, not sprites.
// Colours follow the theme: the scene background and the grid are read from the design tokens on <html>
// (styles.css) and re-applied when data-theme changes; the labels and leaders use the same tokens through CSS.
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from "vue";

import { ApiError, api, errorMessage } from "../lib/api";
import { sentence } from "../lib/labels";
import type { Scene, SceneObject } from "../lib/types";
import { lengthMm } from "../lib/units";

const props = defineProps<{ run_id: string }>();

const scene = ref<Scene | null>(null);
const error = ref<string | null>(null);
const refused = ref(false);
const webgl = ref(true);
const stage = ref<HTMLDivElement | null>(null);
const canvasHost = ref<HTMLDivElement | null>(null);
const size = ref({ w: 640, h: 400 });

interface LabelBox {
  id: string;
  text: string;
  color: string;
  x: number;
  y: number;
  w: number;
  h: number;
  ax: number;
  ay: number;
  side: "left" | "right";
}
const labels = ref<LabelBox[]>([]);
const hiddenLabels = ref(0);
const labelled = computed<SceneObject[]>(() => (scene.value?.objects ?? []).filter((o) => !!o.label));
// manufacturer models (OUT-016): how many objects carry one and how many have loaded and replaced their primitive
const modelsTotal = computed(() => (scene.value?.objects ?? []).filter((o) => !!o.model).length);
const modelsLoaded = ref(0);
const modelsFailed = ref(0);

const LABEL_H = 22;
const PITCH = 26;
const PAD = 6;
const GAP = 8; // px between a callout column and the aircraft
const VIEW_DIR = new THREE.Vector3(0.9, -1.1, 0.8).normalize(); // the opening view: from the front right, above

interface Rect {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}
// the aircraft's box projected to the stage (px), recomputed every frame; the stage carries it for the browser tests
const modelRect = ref<Rect | null>(null);

let camera: THREE.PerspectiveCamera | null = null;
let renderer: THREE.WebGLRenderer | null = null;
let controls: OrbitControls | null = null;
let three: THREE.Scene | null = null;
let grid: THREE.GridHelper | null = null;
let span = 1;
let modelBox = new THREE.Box3(); // the whole aircraft, rotor discs included, from the scene's own sizes and positions
let anchors: Array<{ obj: SceneObject; v: THREE.Vector3 }> = [];
let resizeObserver: ResizeObserver | null = null;
let themeObserver: MutationObserver | null = null;
let frameRequested = false;

onMounted(async () => {
  try {
    scene.value = await api.get<Scene>(`/api/builds/${encodeURIComponent(props.run_id)}/visual.json`);
  } catch (e) {
    if (e instanceof ApiError && e.status === 409) {
      refused.value = true; // a refusal has no aircraft to draw: said plainly, never as an error
      return;
    }
    error.value = errorMessage(e);
    return;
  }
  await nextTick();
  setup();
});

onBeforeUnmount(() => {
  themeObserver?.disconnect();
  resizeObserver?.disconnect();
  controls?.dispose();
  renderer?.dispose();
});

function measure() {
  const w = Math.max(240, stage.value?.clientWidth ?? 640);
  const h = Math.round(Math.min(520, Math.max(280, w * 0.62)));
  size.value = { w, h };
}

/** The callout columns for a stage width: two beside the aircraft from 640 px, one on the right below; at least 96 px each. */
function columns(w: number): { both: boolean; colW: number } {
  return w >= 640 ? { both: true, colW: Math.min(260, Math.max(96, Math.floor(w * 0.22))) } : { both: false, colW: Math.max(96, Math.floor(w * 0.4)) };
}

/** The stage region the aircraft is fitted into: between the columns, inside the padding. */
function modelRegion(w: number, h: number): Rect {
  const { both, colW } = columns(w);
  return { x0: both ? PAD + colW + GAP : PAD, y0: PAD, x1: w - PAD - colW - GAP, y1: h - PAD };
}

/** The box around every scene object: a rotated box by its rotated footprint, a cylinder or disc by its larger diameter. */
function sceneBox(objects: SceneObject[]): THREE.Box3 {
  const box = new THREE.Box3();
  for (const o of objects) {
    const [a, b, c] = o.size;
    let hx = a / 2;
    let hy = b / 2;
    if (o.shape !== "box") hx = hy = Math.max(a, b) / 2;
    else if (o.rot_z) {
      const cs = Math.abs(Math.cos(o.rot_z));
      const sn = Math.abs(Math.sin(o.rot_z));
      hx = (a * cs + b * sn) / 2;
      hy = (a * sn + b * cs) / 2;
    }
    box.expandByPoint(new THREE.Vector3(o.pos[0] - hx, o.pos[1] - hy, o.pos[2] - c / 2));
    box.expandByPoint(new THREE.Vector3(o.pos[0] + hx, o.pos[1] + hy, o.pos[2] + c / 2));
  }
  return box;
}

/** The aircraft's box on the stage, in px: the bounds of its eight corners through the camera. */
function projectedRect(): Rect {
  const { w, h } = size.value;
  const r: Rect = { x0: Infinity, y0: Infinity, x1: -Infinity, y1: -Infinity };
  for (const x of [modelBox.min.x, modelBox.max.x])
    for (const y of [modelBox.min.y, modelBox.max.y])
      for (const z of [modelBox.min.z, modelBox.max.z]) {
        const p = new THREE.Vector3(x, y, z).project(camera!);
        const sx = ((p.x + 1) / 2) * w;
        const sy = ((1 - p.y) / 2) * h;
        r.x0 = Math.min(r.x0, sx);
        r.x1 = Math.max(r.x1, sx);
        r.y0 = Math.min(r.y0, sy);
        r.y1 = Math.max(r.y1, sy);
      }
  return r;
}

/** Frame the aircraft between the callout columns (WEB-028): the camera keeps the opening direction and looks at the
 *  aircraft's centre, a view offset moves the picture to the region's centre, and the distance is the nearest at which the
 *  projected box fits the region (bisection: the box only shrinks as the camera backs away). Called at setup and on resize. */
function fitCamera() {
  if (!camera || modelBox.isEmpty()) return;
  const { w, h } = size.value;
  const region = modelRegion(w, h);
  const centre = modelBox.getCenter(new THREE.Vector3());
  const radius = Math.max(1, modelBox.getSize(new THREE.Vector3()).length() / 2);
  camera.aspect = w / h;
  camera.setViewOffset(w, h, Math.round(w / 2 - (region.x0 + region.x1) / 2), 0, w, h);
  const place = (d: number) => {
    camera!.position.copy(centre).addScaledVector(VIEW_DIR, d);
    camera!.far = Math.max(span * 50, d + radius * 4);
    camera!.lookAt(centre);
    camera!.updateProjectionMatrix();
    camera!.updateMatrixWorld();
  };
  const fits = () => {
    const q = projectedRect();
    return q.x0 >= region.x0 && q.x1 <= region.x1 && q.y0 >= region.y0 && q.y1 <= region.y1;
  };
  let lo = radius * 1.05;
  let hi = radius * 60;
  for (let i = 0; i < 40; i++) {
    const mid = (lo + hi) / 2;
    place(mid);
    if (fits()) hi = mid;
    else lo = mid;
  }
  place(hi);
  if (controls) {
    controls.target.copy(centre);
    controls.maxDistance = Math.max(span * 6, hi * 2);
    controls.update();
  }
}

function geometryFor(o: SceneObject): THREE.BufferGeometry {
  const [a, b, c] = o.size;
  if (o.shape === "box") return new THREE.BoxGeometry(a, b, c);
  const geo = o.shape === "cylinder" ? new THREE.CylinderGeometry(a / 2, b / 2, c, 32) : new THREE.CylinderGeometry(a / 2, a / 2, c, 48);
  geo.rotateX(Math.PI / 2); // the scene is z-up
  return geo;
}

/** A design token from <html> (styles.css), empty when the stylesheet does not define it. */
function token(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

/** Scene background and grid from the current theme's tokens; called at setup and whenever data-theme changes. */
function applyTheme() {
  if (!three) return;
  const background = token("--rf-surface-2");
  three.background = background ? new THREE.Color(background) : null; // null: the stage's own themed background shows through
  if (grid) {
    three.remove(grid);
    grid.geometry.dispose();
    for (const m of Array.isArray(grid.material) ? grid.material : [grid.material]) m.dispose();
  }
  const centre = token("--rf-edge-strong");
  const lines = token("--rf-edge");
  grid = centre && lines ? new THREE.GridHelper(span * 2, 20, new THREE.Color(centre), new THREE.Color(lines)) : new THREE.GridHelper(span * 2, 20);
  grid.rotation.x = Math.PI / 2;
  three.add(grid);
  requestFrame();
}

function setup() {
  const s = scene.value;
  if (!s || !stage.value) return;
  measure();
  const { w, h } = size.value;
  span = Math.max(1, s.footprint_mm);
  modelBox = sceneBox(s.objects);

  three = new THREE.Scene();
  camera = new THREE.PerspectiveCamera(45, w / h, 1, span * 50);
  camera.up.set(0, 0, 1);
  camera.position.set(span * 0.9, -span * 1.1, span * 0.8);
  camera.lookAt(0, 0, 0);

  three.add(new THREE.AmbientLight(0xffffff, 0.7));
  const dl = new THREE.DirectionalLight(0xffffff, 0.8);
  dl.position.set(span, -span, span * 2);
  three.add(dl);
  applyTheme();

  anchors = [];
  const loader = modelsTotal.value ? new GLTFLoader() : null;
  for (const o of s.objects) {
    const mat = new THREE.MeshStandardMaterial({ color: o.color, transparent: !!o.opacity, opacity: o.opacity ?? 1 });
    const mesh = new THREE.Mesh(geometryFor(o), mat);
    mesh.position.set(o.pos[0], o.pos[1], o.pos[2]);
    if (o.rot_z) mesh.rotation.z = o.rot_z;
    three.add(mesh);
    if (o.label) anchors.push({ obj: o, v: new THREE.Vector3(o.pos[0], o.pos[1], o.pos[2]) });
    if (o.model && loader) loadModel(loader, o, mesh);
  }

  try {
    renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(w, h);
    renderer.domElement.style.display = "block";
    renderer.domElement.style.width = "100%";
    renderer.domElement.style.height = `${h}px`;
    canvasHost.value?.appendChild(renderer.domElement);
  } catch {
    webgl.value = false; // no WebGL here: the labels, legend and dimensions still work from the camera maths
    renderer = null;
  }

  controls = new OrbitControls(camera, stage.value);
  controls.enableDamping = false;
  controls.minDistance = span * 0.4;
  controls.maxDistance = span * 6;
  controls.addEventListener("change", requestFrame);
  fitCamera();

  resizeObserver = new ResizeObserver(() => {
    measure();
    const { w: nw, h: nh } = size.value;
    fitCamera();
    if (renderer) {
      renderer.setSize(nw, nh);
      renderer.domElement.style.height = `${nh}px`;
    }
    requestFrame();
  });
  resizeObserver.observe(stage.value);

  // the theme toggle flips data-theme on <html>; the scene follows (docs/SERVICE.md)
  themeObserver = new MutationObserver(() => applyTheme());
  themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  frame();
}

/** Replace the primitive with the manufacturer's glTF once it loads: centred on the object's position, rescaled only when
 *  its size disagrees with the catalogue's dimensions by more than 50 % (a model in metres or centimetres). */
function loadModel(loader: GLTFLoader, o: SceneObject, placeholder: THREE.Mesh) {
  if (!o.model) return;
  loader.load(
    o.model.url,
    (gltf) => {
      if (!three) return;
      const g = gltf.scene;
      const box = new THREE.Box3().setFromObject(g);
      const ext = new THREE.Vector3();
      box.getSize(ext);
      const want = Math.max(...o.size);
      const have = Math.max(ext.x, ext.y, ext.z);
      if (have > 0 && (have / want > 1.5 || want / have > 1.5)) g.scale.setScalar(want / have);
      const centre = new THREE.Vector3();
      new THREE.Box3().setFromObject(g).getCenter(centre);
      g.position.set(o.pos[0] - centre.x, o.pos[1] - centre.y, o.pos[2] - centre.z);
      if (o.rot_z) g.rotation.z = o.rot_z;
      g.userData.rotorforgeModel = o.id;
      three.remove(placeholder);
      three.add(g);
      modelsLoaded.value += 1;
      requestFrame();
    },
    undefined,
    () => {
      modelsFailed.value += 1; // the primitive stays; the legend still says a model exists
    },
  );
}

function requestFrame() {
  if (frameRequested) return;
  frameRequested = true;
  requestAnimationFrame(() => {
    frameRequested = false;
    frame();
  });
}

function frame() {
  if (renderer && three && camera) renderer.render(three, camera);
  layoutLabels();
}

/** Callout layout: anchors projected to screen, labels stacked per side at a fixed pitch, kept inside the stage. */
function layoutLabels() {
  if (!camera) return;
  const { w, h } = size.value;
  const { both, colW } = columns(w);
  const region = modelRegion(w, h);
  const mid = (region.x0 + region.x1) / 2;
  const fit = Math.max(1, Math.floor((h - 2 * PAD - LABEL_H) / PITCH) + 1);
  const items = anchors.map(({ obj, v }) => {
    const p = v.clone().project(camera!);
    return { obj, ax: ((p.x + 1) / 2) * w, ay: ((1 - p.y) / 2) * h };
  });
  const r = projectedRect();
  modelRect.value = { x0: Math.round(r.x0), y0: Math.round(r.y0), x1: Math.round(r.x1), y1: Math.round(r.y1) };
  const left = both ? items.filter((i) => i.ax < mid).sort((a, b) => a.ay - b.ay) : [];
  const right = (both ? items.filter((i) => i.ax >= mid) : items.slice()).sort((a, b) => a.ay - b.ay);
  if (both) {
    while (left.length > fit && right.length < fit) right.push(left.pop()!);
    while (right.length > fit && left.length < fit) left.push(right.pop()!);
  }
  left.sort((a, b) => a.ay - b.ay);
  right.sort((a, b) => a.ay - b.ay);
  let hidden = 0;
  const out: LabelBox[] = [];
  const place = (col: typeof items, side: "left" | "right") => {
    const visible = col.slice(0, fit);
    hidden += col.length - visible.length;
    const ys = visible.map((i) => i.ay - LABEL_H / 2);
    for (let i = 0; i < ys.length; i++) ys[i] = Math.max(i === 0 ? PAD : ys[i - 1] + PITCH, ys[i]);
    const maxY = h - PAD - LABEL_H;
    for (let i = ys.length - 1; i >= 0; i--) ys[i] = Math.min(i === ys.length - 1 ? maxY : ys[i + 1] - PITCH, ys[i]);
    visible.forEach((it, i) => {
      out.push({ id: it.obj.id, text: it.obj.label ?? "", color: it.obj.color, x: side === "left" ? PAD : w - PAD - colW, y: ys[i], w: colW, h: LABEL_H, ax: it.ax, ay: it.ay, side });
    });
  };
  place(left, "left");
  place(right, "right");
  labels.value = out;
  hiddenLabels.value = hidden;
}

function leaderEnd(l: LabelBox): { x: number; y: number } {
  return { x: l.side === "left" ? l.x + l.w : l.x, y: l.y + l.h / 2 };
}
</script>

<template>
  <div data-testid="visual3d" :data-models-total="modelsTotal" :data-models-loaded="modelsLoaded" :data-models-failed="modelsFailed">
    <p v-if="refused" class="text-sm text-muted" data-testid="visual-refused">This run is a refusal, so it has no 3D visual.</p>
    <p v-else-if="error" class="rf-alert-danger" role="alert">{{ error }}</p>
    <p v-else-if="!scene" class="text-sm text-muted">Loading</p>
    <template v-if="scene">
      <p class="mb-3 text-sm text-text" data-testid="visual-dimensions">
        <span class="font-semibold text-ink">{{ sentence(scene.title) }}</span>: {{ scene.rotors }} rotors, footprint {{ lengthMm(scene.footprint_mm) }} across the propeller tips, wheelbase
        {{ lengthMm(scene.wheelbase_mm) }}.
      </p>
      <div
        ref="stage"
        class="relative w-full max-w-full touch-none overflow-hidden rounded-lg border border-edge bg-surface-2 select-none"
        :style="{ height: `${size.h}px` }"
        :data-model-box="modelRect ? `${modelRect.x0} ${modelRect.y0} ${modelRect.x1} ${modelRect.y1}` : ''"
        data-testid="visual-stage"
        role="img"
        :aria-label="`3D visual of ${sentence(scene.title)}`"
      >
        <div ref="canvasHost" class="absolute inset-0"></div>
        <p v-if="!webgl" class="rf-alert-info absolute top-2 left-2 right-2 mx-auto max-w-sm text-xs">
          WebGL is not available here. Labels and dimensions are still placed from the scene.
        </p>
        <svg class="pointer-events-none absolute inset-0 text-muted" :width="size.w" :height="size.h" aria-hidden="true">
          <g v-for="l in labels" :key="`lead-${l.id}`">
            <line :x1="l.ax" :y1="l.ay" :x2="leaderEnd(l).x" :y2="leaderEnd(l).y" stroke="currentColor" stroke-width="1" />
            <circle :cx="l.ax" :cy="l.ay" r="2.5" :fill="l.color" stroke="currentColor" stroke-width="0.8" data-testid="visual-anchor" />
          </g>
        </svg>
        <div class="pointer-events-none absolute inset-0">
          <div
            v-for="l in labels"
            :key="l.id"
            class="absolute truncate rounded border border-edge bg-surface/90 px-1.5 text-xs leading-[20px] text-text"
            :style="{ left: `${l.x}px`, top: `${l.y}px`, width: `${l.w}px`, height: `${l.h}px` }"
            :title="l.text"
            data-testid="visual-label"
          >
            <span class="mr-1 inline-block h-2 w-2 rounded-sm align-middle" :style="{ background: l.color }" aria-hidden="true"></span>{{ l.text }}
          </div>
        </div>
      </div>
      <p class="rf-help">Drag to orbit and scroll to zoom. Shapes are simplified; sizes and positions are the engine's, in mm.</p>
      <p v-if="hiddenLabels" class="rf-help">Labels without room beside the drawing: {{ hiddenLabels }}. The legend lists every part.</p>
      <h3 class="mt-4 text-sm font-semibold">Legend</h3>
      <ul class="mt-2 grid grid-cols-1 gap-x-4 gap-y-1.5 text-sm sm:grid-cols-2" data-testid="visual-legend">
        <li v-for="o in labelled" :key="o.id" class="flex items-start gap-2" data-testid="visual-legend-item">
          <span class="mt-1 inline-block h-3 w-3 shrink-0 rounded-sm border border-edge" :style="{ background: o.color }" aria-hidden="true"></span>
          <span>{{ o.label }}<template v-if="o.model"> <span class="text-xs text-muted" :title="`Licence: ${o.model.licence}`">(manufacturer model)</span></template></span>
        </li>
      </ul>
    </template>
  </div>
</template>
