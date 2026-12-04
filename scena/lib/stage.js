// Three.js stage: renderer + tone mapping + environment lighting + bloom, and the timeline hook.
// Resolved through the import map in index.html ("three" and "three/addons/").
import * as THREE from 'three';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';
import { ShaderPass } from 'three/addons/postprocessing/ShaderPass.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';

export * from './math.js';
export { THREE };

/**
 * Creates renderer, scene, camera and post-processing.
 *  - preserveDrawingBuffer is required: the screenshot is taken after seek() returns.
 *  - The composer renders into a 4x multisampled HDR target (antialiasing + values above 1.0 for bloom).
 *  - A built-in studio environment (no files to download) gives metals and glass something to reflect.
 *  - The `renderer.setPixelRatio(devicePixelRatio)` call is what makes `render.mjs --scale 2` give sharper output.
 */
export function createStage({
  background = 0x05060a,
  alpha = new URLSearchParams(location.search).has('alpha'),
  fov = 40,
  exposure = 1.0,
  envIntensity = 0.6,
  bloom = { strength: 0.8, radius: 0.6, threshold: 0.85 }, // set to null to disable
  maxHDR = 16, // brightest value that reaches the bloom; set to null to disable
} = {}) {
  const transparent = Boolean(alpha || background === null);
  const w = window.innerWidth, h = window.innerHeight, dpr = window.devicePixelRatio || 1;

  const renderer = new THREE.WebGLRenderer({
    antialias: true,
    preserveDrawingBuffer: true,
    powerPreference: 'high-performance',
    alpha: transparent,
  });
  renderer.setPixelRatio(dpr);
  renderer.setSize(w, h);
  if (transparent) {
    renderer.setClearColor(0x000000, 0);
    document.documentElement.style.background = 'transparent';
    document.body.style.background = 'transparent';
  }
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = exposure;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  document.body.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  if (!transparent) scene.background = new THREE.Color(background);
  const pmrem = new THREE.PMREMGenerator(renderer);
  scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  scene.environmentIntensity = envIntensity;

  const camera = new THREE.PerspectiveCamera(fov, w / h, 0.1, 200);

  const target = new THREE.WebGLRenderTarget(w * dpr, h * dpr, { type: THREE.HalfFloatType, samples: 4 });
  const composer = new EffectComposer(renderer, target);
  composer.setPixelRatio(dpr);
  composer.setSize(w, h);
  composer.addPass(new RenderPass(scene, camera));
  // UnrealBloomPass blends additively with alpha=1.0, turning empty background opaque; skip bloom in alpha mode.
  const useBloom = bloom && !transparent;
  let bloomPass = null;
  if (useBloom && maxHDR) {
    // A one-pixel specular highlight can be hundreds of times brighter than 1.0 (glancing angles on clearcoat);
    // the bloom blurs it into a visible square "firefly". Tone mapping makes 16 and 200 look the same white,
    // so clamping here only changes the glow.
    composer.addPass(new ShaderPass({
      uniforms: { tDiffuse: { value: null }, maxHDR: { value: maxHDR } },
      vertexShader: 'varying vec2 vUv; void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
      fragmentShader: 'uniform sampler2D tDiffuse; uniform float maxHDR; varying vec2 vUv;'
        + 'void main() { vec4 c = texture2D(tDiffuse, vUv); gl_FragColor = vec4(min(c.rgb, vec3(maxHDR)), c.a); }',
    }));
  }
  if (useBloom) {
    bloomPass = new UnrealBloomPass(new THREE.Vector2(w, h), bloom.strength, bloom.radius, bloom.threshold);
    composer.addPass(bloomPass);
  }
  composer.addPass(new OutputPass()); // applies tone mapping + sRGB conversion last

  const resize = () => {
    const nw = Math.max(1, window.innerWidth), nh = Math.max(1, window.innerHeight);
    const ndpr = window.devicePixelRatio || 1;
    camera.aspect = nw / nh;
    camera.updateProjectionMatrix();
    renderer.setPixelRatio(ndpr);
    renderer.setSize(nw, nh);
    composer.setPixelRatio(ndpr);
    composer.setSize(nw, nh);
  };
  window.addEventListener('resize', resize);

  return { THREE, renderer, scene, camera, composer, bloomPass, alpha: transparent, resize, render: () => composer.render() };
}

/**
 * Lets `render.mjs --qa` check 3D text (a text mesh, a plane with a canvas texture) against the frame edges and the
 * safe area, like HTML text: call it once per text object. The object's on-screen box is reported through
 * window.__qaText() while it is visible, in front of the camera and at least 30% opaque.
 */
const trackedText = [];
export function trackText(object, label, camera) {
  trackedText.push({ object, label: String(label), camera });
  window.__qaText = () => trackedText.flatMap(({ object, label, camera }) => {
    for (let o = object; o; o = o.parent) if (!o.visible) return [];
    const mats = [object.material].flat().filter(Boolean);
    if (mats.length && mats.every((m) => m.transparent && m.opacity < 0.3)) return [];
    const box = new THREE.Box3().setFromObject(object);
    if (box.isEmpty()) return [];
    camera.updateMatrixWorld();
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (let i = 0; i < 8; i++) {
      const p = new THREE.Vector3(i & 1 ? box.max.x : box.min.x, i & 2 ? box.max.y : box.min.y, i & 4 ? box.max.z : box.min.z);
      if (p.clone().applyMatrix4(camera.matrixWorldInverse).z >= -camera.near) return []; // behind or at the camera
      p.project(camera);
      const x = ((p.x + 1) / 2) * innerWidth, y = ((1 - p.y) / 2) * innerHeight;
      x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x); y1 = Math.max(y1, y);
    }
    return [{ text: label, x0, y0, x1, y1 }];
  });
}

/**
 * Connects the scene to the renderer script.
 *   update(t)  - set every animated value for time t (seconds). Must be a pure function of t.
 *   render()   - draw the frame (stage.render)
 * Adding ?live to the page URL plays it as a real-time loop in a normal browser tab for previewing.
 */
export function installTimeline({ duration, update, render }) {
  let lastT = 0;
  const seek = (t) => { lastT = t; update(t); render(); };
  window.__duration = duration;
  window.seek = seek;
  if (new URLSearchParams(location.search).has('live')) {
    const start = performance.now();
    const loop = () => { seek(((performance.now() - start) / 1000) % duration); requestAnimationFrame(loop); };
    requestAnimationFrame(loop);
  } else {
    seek(0); // never leave the first frame black
    window.addEventListener('resize', () => seek(lastT));
  }
  window.__ready = true;
}
