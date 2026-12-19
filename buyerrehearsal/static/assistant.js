import * as THREE from './vendor/three.module.js';
import { buildMira } from './mira-model.js';

let active = null;

// Browsers report word boundaries rather than phonemes. Vowel shapes
// approximate articulation between events; silence always closes the mouth.
function articulation(word, time) {
  if (!word || time < word.start || time >= word.end) return { open: 0, round: 0 };
  const phase = ((time - word.start) / (word.end - word.start)) * word.sounds.length;
  const letter = word.sounds[Math.floor(phase)];
  const amplitude = Math.pow(Math.sin((phase % 1) * Math.PI), 0.66);
  const round = /[uoōúóоуұөүёю]/iu.test(letter);
  const closed = /[mbpмбп]/iu.test(letter);
  return { open: amplitude * (closed ? 0.13 : round ? 0.88 : 0.68), round: round ? amplitude : 0 };
}

function freeResources(scene) {
  const resources = new Set();
  scene.traverse((obj) => {
    if (obj.geometry) resources.add(obj.geometry);
    if (obj.material) resources.add(obj.material);
  });
  resources.forEach((resource) => resource.dispose());
}

class Mira {
  constructor(container, options) {
    this.container = container;
    this.reduced = options.motion === 'reduced';
    this.paused = false;
    this.visible = true;
    this.time = 0;
    this.state = 'idle';
    container.classList.add('mira-host');
    this.bubble = document.createElement('div');
    this.bubble.className = 'assistant-bubble';
    this.bubble.setAttribute('role', 'status');
    this.bubble.innerHTML = '<b></b><span></span>';
    this.bubble.querySelector('b').textContent = options.name || 'Mira';
    this.bubble.querySelector('span').textContent = options.text || '';
    this.viewer = document.createElement('div');
    this.viewer.className = 'mira-viewer';
    this.viewer.setAttribute('aria-hidden', 'true');
    container.append(this.viewer, this.bubble);

    // Probe before constructing a WebGLRenderer to avoid noisy WebGL errors
    // on devices where acceleration is intentionally unavailable.
    const canvas = document.createElement('canvas');
    canvas.className = 'assistant-canvas';
    try {
      const context = canvas.getContext('webgl2', {
        alpha: true,
        antialias: true,
        powerPreference: 'low-power',
      });
      if (context) this.renderer = new THREE.WebGLRenderer({ canvas, context, alpha: true, antialias: true });
    } catch {
      this.renderer = null;
    }
    if (!this.renderer) {
      this.viewer.classList.add('assistant-fallback');
      this.viewer.innerHTML = '<img src="/static/mira.svg" alt=""><small></small>';
      this.viewer.querySelector('small').textContent = options.fallbackLabel || '2D';
      return;
    }
    this.viewer.append(canvas);
    this.button = document.createElement('button');
    this.button.type = 'button';
    this.button.className = 'assistant-pause';
    this.button.title = options.pauseLabel || 'Pause';
    this.button.setAttribute('aria-label', this.button.title);
    this.button.setAttribute('aria-pressed', 'false');
    this.button.onclick = () => this.togglePause();
    this.button.hidden = this.reduced;
    container.append(this.button);

    this.scene = new THREE.Scene();
    this.camera = new THREE.OrthographicCamera(-2, 2, 3, -1, 0.1, 30);
    this.camera.position.set(0, 2.08, 9);
    this.camera.lookAt(0, 1.505, 0);
    const light = (color, intensity, x, y, z) => {
      const lamp = new THREE.DirectionalLight(color, intensity);
      lamp.position.set(x, y, z);
      this.scene.add(lamp);
    };
    this.scene.add(new THREE.HemisphereLight(0xfffaff, 0xe5ccff, 1.54));
    light(0xfff5de, 2.14, -3, 5, 4);
    light(0xd9eaff, 0.72, 3, 1, 3);
    light(0xffcbcf, 2.7, 1, 3, -3);
    this.updateRig = buildMira(this.scene);
    this.resize = () => {
      const width = this.viewer.clientWidth,
        height = this.viewer.clientHeight;
      if (width <= 0 || height <= 0) return;
      const aspect = width / height;
      const span = Math.max(3.24, 3.18 / aspect);
      this.camera.left = (-span * aspect) / 2;
      this.camera.right = (span * aspect) / 2;
      this.camera.top = span / 2;
      this.camera.bottom = -span / 2;
      this.camera.updateProjectionMatrix();
      this.renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 1.75));
      this.renderer.setSize(width, height, false);
      this.draw(0);
    };
    this.resizeObserver = new ResizeObserver(this.resize);
    this.resizeObserver.observe(this.viewer);
    this.visibility = () => this.start();
    document.addEventListener('visibilitychange', this.visibility);
    this.intersection = new IntersectionObserver((entries) => {
      this.visible = entries.some((entry) => entry.isIntersecting);
      this.start();
    });
    this.intersection.observe(container);
    this.tick = this.tick.bind(this);
    this.resize();
  }

  togglePause() {
    this.paused = !this.paused;
    this.button.setAttribute('aria-pressed', String(this.paused));
    this.button.classList.toggle('on', this.paused);
    this.start();
  }
  set(name, text) {
    const label = this.bubble.querySelector('span');
    this.demonstrating = name === 'speak' && this.state === 'gesture' && text === label.textContent;
    this.state = name;
    this.container.dataset.state = name;
    this.bubble.className = 'assistant-bubble state-' + name;
    if (text) label.textContent = text;
    if (name !== 'speak') this.word = null;
    if (this.renderer && !this.paused && this.visible) this.draw(this.reduced ? 0 : 0.016);
  }
  say(text, ms) {
    if (this.state !== 'speak' || !this.renderer || this.reduced || this.paused) return;
    const start = performance.now();
    const len = Math.max(75, Math.min(1600, Number(ms) || 310));
    const sounds = String(text)
      .toLowerCase()
      .match(/[aeiouáéíóúōmbpаеиоуыэюяёәіұүөмбп]|[\u3400-\u9fff]/gu) || ['a'];
    this.word = { start, end: start + len, sounds: sounds.slice(0, Math.max(1, Math.round(len / 78))) };
  }
  draw(dt) {
    this.time += dt;
    this.updateRig(
      this.state,
      this.time,
      dt,
      articulation(this.word, performance.now()),
      this.reduced,
      this.demonstrating,
    );
    this.renderer.render(this.scene, this.camera);
  }
  get awake() {
    return this.visible && !document.hidden && !this.paused && this.renderer && this === active;
  }
  tick(now) {
    if (!this.awake) return;
    if (now - this.last >= 1000 / 35) {
      this.draw(Math.min(0.085, (now - this.last) / 1000));
      this.last = now;
    }
    this.frame = requestAnimationFrame(this.tick);
  }
  start() {
    cancelAnimationFrame(this.frame);
    if (!this.awake) return;
    this.last = performance.now();
    if (this.reduced) this.draw(0);
    else this.frame = requestAnimationFrame(this.tick);
  }
  destroy() {
    cancelAnimationFrame(this.frame);
    this.resizeObserver?.disconnect();
    this.intersection?.disconnect();
    document.removeEventListener('visibilitychange', this.visibility);
    if (this.scene) freeResources(this.scene);
    this.renderer?.dispose();
    this.renderer?.forceContextLoss();
    this.container.replaceChildren();
    this.container.classList.remove('mira-host');
  }
}

export function mountAssistant(container, options = {}) {
  stopAssistant();
  if (!container) return null;
  active = new Mira(container, options);
  active.set('greet');
  active.start();
  return active;
}
export function assistantState(name, text) {
  active?.set(name, text);
}
export function assistantWord(text, durationMs) {
  active?.say(text, durationMs);
}
export function stopAssistant() {
  active?.destroy();
  active = null;
}
