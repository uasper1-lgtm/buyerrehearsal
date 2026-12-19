// Mira, a pocket-sized sound engineer. All coordinates are in rig space.
// The face patch and markings follow the same surface as the head.
import * as T from './vendor/three.module.js';

const { sin, cos, PI, abs, pow, max } = Math;
const mix = T.MathUtils.lerp;
const point = (x, y, z) => new T.Vector3(x, y, z);

function group(parent, x = 0, y = 0, z = 0) {
  const g = new T.Group();
  g.position.set(x, y, z);
  parent.add(g);
  return g;
}

function mesh(parent, geo, mat, x = 0, y = 0, z = 0) {
  const m = new T.Mesh(geo, mat);
  m.position.set(x, y, z);
  parent.add(m);
  return m;
}

function gradient(geo, bottom, top, minY = -1, maxY = 1) {
  const positions = geo.attributes.position;
  const base = new T.Color(bottom);
  const high = new T.Color(top);
  const tint = new T.Color();
  const colors = [];
  for (let i = 0; i < positions.count; i++) {
    const y = positions.getY(i);
    tint.lerpColors(base, high, T.MathUtils.smoothstep(y, minY, maxY));
    colors.push(tint.r, tint.g, tint.b);
  }
  geo.setAttribute('color', new T.Float32BufferAttribute(colors, 3));
  return geo;
}

// A rounded triangular profile, widest at the cheeks. The patch uses its
// positive Z solution so turning Mira's head never lifts her face off the fur.
const headWidth = (y) => 1.02 * (1 - 0.1 * y);
const headHeight = 0.852;
const headDepth = 0.774;
const exp = 2.36;
const bend = (n) => Math.sign(n) * pow(abs(n), 2 / exp);
function front(x, y) {
  return (
    headDepth * pow(max(0.001, 1 - pow(abs(y / headHeight), exp) - pow(abs(x / headWidth(y)), exp)), 1 / exp)
  );
}

function sculptHead() {
  const geo = new T.SphereGeometry(1, 56, 36);
  const p = geo.attributes.position;
  for (let i = 0; i < p.count; i++) {
    const y = bend(p.getY(i)) * headHeight;
    p.setXYZ(i, bend(p.getX(i)) * headWidth(y), y, bend(p.getZ(i)) * headDepth);
  }
  geo.computeVertexNormals();
  return gradient(geo, 0x5521c2, 0x9b7aff, -0.82, 0.75);
}

// Sample a parametric disk onto the head. The scalloped upper edge leaves
// room for the widow's peak between the eyebrows.
function mask(radius, shape, offset, rings = 14, steps = 66) {
  const vertices = [],
    indices = [];
  for (let i = 0; i <= rings; i++) {
    for (let j = 0; j < steps; j++) {
      const t = (j * 2 * PI) / steps;
      const [x, y] = shape((bend(cos(t)) * i) / rings, (bend(sin(t)) * i) / rings);
      vertices.push(x, y, front(x, y) + offset + radius * (1 - (i / rings) ** 3));
      if (i) {
        const a = (i - 1) * steps + j,
          b = (i - 1) * steps + ((j + 1) % steps);
        indices.push(a, a + steps, b + steps, a, b + steps, b);
      }
    }
  }
  const geo = new T.BufferGeometry();
  geo.setAttribute('position', new T.Float32BufferAttribute(vertices, 3));
  geo.setIndex(indices);
  geo.computeVertexNormals();
  return geo;
}

function cord(parent, mat, points, radius, segments = 24) {
  const path = new T.CatmullRomCurve3(points.map((p) => point(...p)));
  return mesh(parent, new T.TubeGeometry(path, segments, radius, 9, false), mat);
}

function star(parent, mat, x, y, z, size) {
  const shape = new T.Shape();
  shape.moveTo(0, 1);
  for (const [tx, ty] of [
    [-0.8, 0],
    [0, -1],
    [0.8, 0],
    [0, 1],
  ]) {
    shape.quadraticCurveTo(0, 0, tx, ty);
  }
  const obj = mesh(parent, new T.ShapeGeometry(shape), mat, x, y, z);
  obj.scale.setScalar(size);
  return obj;
}

function shadow(scene) {
  // Compact translucent contact falloff. It follows the feet during jumps.
  const geo = new T.PlaneGeometry(2.7, 1.25);
  const material = new T.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    uniforms: { power: { value: 0.36 } },
    vertexShader:
      'varying vec2 v; void main(){v=uv;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',
    fragmentShader:
      'varying vec2 v;uniform float power;void main(){ vec2 p=2.*v-1.;gl_FragColor=vec4(.22,.11,.52,power*exp(-4.3*dot(p,p))); }',
  });
  const m = mesh(scene, geo, material, 0, 0.015, 0.04);
  m.rotation.x = -1.26;
  return material.uniforms.power;
}

const palettes = () => {
  const matte = (color, roughness = 0.6) => new T.MeshStandardMaterial({ color, roughness });
  const lit = (color) => new T.MeshBasicMaterial({ color });
  return {
    velvet: new T.MeshStandardMaterial({ vertexColors: true, roughness: 0.65 }),
    ink: matte(0x201942, 0.36),
    navy: matte(0x383266, 0.43),
    gum: matte(0x5c5395),
    lilac: matte(0xc0a6ff),
    deep: matte(0x5631c1),
    purple: matte(0x7550ed),
    fur: matte(0x8d67ff),
    cream: matte(0xfff4e4),
    cheek: matte(0xff9f98),
    toe: matte(0xff983f),
    yellow: matte(0xffc04a),
    pupil: matte(0x1c133b, 0.27),
    iris: matte(0x6246ae, 0.38),
    mouth: matte(0x441036),
    tongue: matte(0xff667d),
    eyeLight: lit(0xffffff),
    glow: lit(0x8affdf),
    gold: lit(0xffc451),
  };
};

export function buildMira(scene) {
  const p = palettes();
  const unit = new T.SphereGeometry(1, 32, 21);
  const detail = new T.SphereGeometry(1, 16, 10);
  function ball(parent, mat, x, y, z, w, h, d, rz = 0) {
    const m = mesh(parent, Math.max(w, h, d) < 0.18 ? detail : unit, mat, x, y, z);
    m.scale.set(w, h, d);
    m.rotation.z = rz;
    return m;
  }
  const contact = shadow(scene);
  const base = group(scene);
  const body = group(base, 0, 0.45, 0);
  const head = group(body, 0, 1.55, 0);
  const sides = [-1, 1];

  // Hoodie, high collar, embroidered sound-wave badge, and two-tone shoes.
  const torso = mesh(
    body,
    gradient(new T.SphereGeometry(1, 40, 32), 0x4522ab, 0xa37dff),
    p.velvet,
    0,
    0.47,
    0,
  );
  torso.scale.set(0.7, 0.78, 0.57);
  ball(body, p.deep, 0, 0.81, 0, 0.73, 0.255, 0.61);
  ball(body, p.purple, 0, 0.8, 0.04, 0.722, 0.18, 0.615);
  ball(body, p.cream, 0, 0.365, 0.405, 0.389, 0.378, 0.204);
  const badge = group(body, 0.01, 0.4, 0.604);
  for (const [i, h] of [0.049, 0.094, 0.132, 0.081, 0.046].entries()) {
    ball(badge, p.deep, (i - 2) * 0.067, 0, -0.014 * abs(i - 2), 0.023, h, 0.028);
  }
  for (const s of sides) {
    const foot = group(base, 0.382 * s, 0.18, 0.146);
    foot.rotation.y = s * 0.23;
    ball(foot, p.deep, 0, 0.11, -0.085, 0.257, 0.25, 0.23);
    ball(foot, p.cream, 0, -0.04, 0, 0.331, 0.129, 0.405);
    ball(foot, p.toe, 0, 0.017, 0, 0.333, 0.176, 0.414);
    ball(foot, p.yellow, 0, 0.09, 0.108, 0.226, 0.126, 0.264);
  }

  mesh(head, sculptHead(), p.velvet);
  const ivory = mask(
    0.055,
    (x, y) => [x * 0.854, -0.12 + y * 0.588 - 0.12 * max(0, y) * Math.exp(-14 * x * x)],
    0.007,
  );
  mesh(head, gradient(ivory, 0xffd7c4, 0xfffcf0, -0.72, 0.25), p.velvet);

  const eyes = [];
  const ears = [];
  for (const s of sides) {
    // Round ears emerge through the padded headband.
    const ear = group(head, s * 0.69, 0.605, -0.09);
    ear.rotation.z = -s * 0.35;
    ears.push(ear);
    ball(ear, p.fur, 0, 0, 0, 0.31, 0.343, 0.242);
    ball(ear, p.deep, 0, 0.026, 0.099, 0.238, 0.253, 0.16);
    ball(ear, p.cheek, 0, 0.04, 0.122, 0.209, 0.221, 0.151);

    const eye = group(head, s * 0.329, -0.049, 0.806);
    eye.rotation.y = s * 0.19;
    const eyeball = group(eye);
    ball(eyeball, p.ink, 0, 0, 0, 0.143, 0.208, 0.068);
    ball(eyeball, p.iris, 0, -0.019, 0.018, 0.124, 0.175, 0.067);
    const pupil = group(eyeball);
    ball(pupil, p.pupil, -s * 0.01, 0.021, 0.032, 0.116, 0.156, 0.064);
    ball(pupil, p.eyeLight, -0.032, 0.075, 0.089, 0.04, 0.045, 0.018);
    ball(pupil, p.eyeLight, 0.052, -0.045, 0.089, 0.017, 0.018, 0.01);

    const brow = group(head, s * 0.354, 0.274, front(0.354, 0.274) + 0.062);
    brow.rotation.y = s * 0.23;
    const arc = [
      [-0.105, -0.018, 0],
      [-0.052, 0.015, 0],
      [0, 0.024, 0],
      [0.06, 0.012, 0],
      [0.109, -0.014, 0],
    ];
    cord(brow, p.navy, arc, 0.032, 10);
    for (const tip of [arc[0], arc.at(-1)]) ball(brow, p.navy, ...tip, 0.032, 0.032, 0.032);
    eyes.push({ s, eye, eyeball, pupil, brow });

    const blush = mask(0.003, (x, y) => [s * 0.577 + x * 0.099, -0.253 + y * 0.051], 0.056, 4, 28);
    mesh(head, blush, p.cheek);
  }
  ball(head, p.ink, 0, -0.202, 0.85, 0.069, 0.044, 0.046);
  const lips = group(head, 0, -0.305, 0.826);
  const shape = new T.Shape();
  shape.moveTo(-0.136, 0.021);
  shape.bezierCurveTo(-0.128, 0.066, 0, -0.008, 0.125, 0.038);
  shape.bezierCurveTo(0.178, 0.048, 0.101, -0.135, 0, -0.128);
  shape.bezierCurveTo(-0.072, -0.128, -0.143, -0.048, -0.136, 0.021);
  mesh(
    lips,
    new T.ExtrudeGeometry(shape, { depth: 0.019, bevelSize: 0.006, bevelThickness: 0.009, bevelSegments: 3 }),
    p.mouth,
  );
  ball(lips, p.tongue, 0, -0.085, 0.029, 0.075, 0.031, 0.015);
  // A soft two-tuft forelock. The tips curve towards the left.
  ball(head, p.fur, -0.09, 0.704, 0.38, 0.121, 0.268, 0.123, 0.65);
  ball(head, p.fur, 0.062, 0.674, 0.398, 0.113, 0.222, 0.11, 0.33);

  // The boom travels around the cheek in 3D; earpads have a contrasting rim.
  const crown = [
    [-1, 0.04, 0.014],
    [-0.96, 0.47, -0.06],
    [-0.65, 0.853, -0.179],
    [0, 0.959, -0.217],
    [0.65, 0.853, -0.179],
    [0.96, 0.47, -0.06],
    [1, 0.04, 0.014],
  ];
  cord(head, p.ink, crown, 0.08, 40);
  cord(
    head,
    p.navy,
    crown.map(([x, y, z]) => [x, y + 0.021, z + 0.032]),
    0.059,
    40,
  );
  for (const s of sides) {
    const earcup = group(head, s * 1.012, -0.034, 0.096);
    earcup.rotation.z = -s * 0.068;
    ball(earcup, p.ink, 0, 0, 0, 0.166, 0.35, 0.32);
    ball(earcup, p.gum, s * 0.067, 0.008, 0.004, 0.143, 0.299, 0.288);
    ball(earcup, p.navy, s * 0.098, 0.008, 0.004, 0.13, 0.273, 0.264);
    ball(earcup, p.glow, s * 0.105, 0.088, 0.247, 0.023, 0.064, 0.023);
  }
  cord(
    head,
    p.ink,
    [
      [1.135, -0.139, 0.177],
      [1.061, -0.392, 0.362],
      [0.863, -0.516, 0.553],
      [0.622, -0.507, 0.725],
      [0.424, -0.455, 0.838],
    ],
    0.029,
  );
  ball(head, p.ink, 0.366, -0.442, 0.844, 0.139, 0.079, 0.081, -0.24);
  ball(head, p.glow, 0.329, -0.43, 0.921, 0.033, 0.013, 0.01, -0.24);

  // Each sleeve is a continuous, tapered quadratic sweep. The first ring
  // starts inside the torso; the last ring sits inside its cuff, even when
  // the pose changes from a hanging paw to one held above the shoulder.
  function sleeve(side) {
    const shape = new T.CylinderGeometry(1, 1, 1, 16, 14, true);
    const positions = shape.attributes.position;
    const normals = shape.attributes.normal;
    const shoulder = point(side * 0.465, 0.627, 0.06);
    const elbow = point(0, 0, 0);
    const wrist = point(0, 0, 0);
    const path = new T.QuadraticBezierCurve3(shoulder, elbow, wrist);
    const tube = mesh(body, shape, p.purple);
    tube.frustumCulled = false;
    const center = point(),
      tangent = point(),
      a = point(),
      b = point();
    const from = point(),
      to = point();
    const forward = point(0, 0, 1),
      up = point(0, 1, 0);
    const cuff = group(body);
    ball(cuff, p.deep, 0, 0, 0, 0.192, 0.11, 0.192);
    ball(cuff, p.fur, 0, 0.05, 0, 0.19, 0.079, 0.19);
    const palm = group(body);
    // Paw pads with three curled digits and a separate thumb.
    ball(palm, p.cream, 0, 0.128, 0, 0.18, 0.183, 0.121);
    for (const d of [-1, 0, 1]) {
      ball(palm, p.cream, d * 0.094, 0.245 - 0.026 * abs(d), 0.003, 0.078, 0.121, 0.083, -d * 0.24);
    }
    ball(palm, p.cream, -side * 0.158, 0.117, 0.021, 0.087, 0.126, 0.087, side * 0.49);
    ball(palm, p.cheek, 0, 0.122, 0.117, 0.088, 0.067, 0.012);
    for (const d of [-1, 0, 1]) {
      ball(palm, p.cheek, d * 0.095, 0.277 - 0.021 * abs(d), 0.078, 0.037, 0.036, 0.012);
    }
    return ({ x, y, z, lift, angle, tilt, twist }, wave) => {
      const wx = x + wave * 0.11;
      wrist.set(side * wx, y, z);
      elbow.set(side * (0.42 + wx * 0.5), lift, z * 0.38);
      for (let i = 0; i <= 14; i++) {
        const t = i / 14,
          radius = 0.202 - 0.05 * t;
        path.getPoint(t, center);
        tangent.lerpVectors(from.subVectors(elbow, shoulder), to.subVectors(wrist, elbow), t).normalize();
        a.crossVectors(tangent, abs(tangent.z) > 0.96 ? up : forward).normalize();
        b.crossVectors(a, tangent);
        for (let j = 0; j <= 16; j++) {
          const n = i * 17 + j,
            phase = (j * PI) / 8;
          const dx = a.x * cos(phase) + b.x * sin(phase);
          const dy = a.y * cos(phase) + b.y * sin(phase);
          const dz = a.z * cos(phase) + b.z * sin(phase);
          normals.setXYZ(n, dx, dy, dz);
          positions.setXYZ(n, center.x + radius * dx, center.y + radius * dy, center.z + radius * dz);
        }
      }
      positions.needsUpdate = normals.needsUpdate = true;
      cuff.position.copy(wrist);
      cuff.quaternion.setFromUnitVectors(up, tangent);
      palm.rotation.set(tilt, side * twist, -side * (angle + wave * 0.4), 'ZXY');
      palm.position.copy(up).applyQuaternion(palm.quaternion).multiplyScalar(0.074).add(wrist);
    };
  }
  const arms = sides.map(sleeve);
  const sparkles = group(base, 0, 1.76, 0.6);
  for (const s of sides) {
    star(sparkles, p.gold, 1.25 * s, 0.91, 0, 0.165);
    star(sparkles, p.eyeLight, 1.35 * s, 0.59, 0, 0.103);
    star(sparkles, p.eyeLight, 1.06 * s, 1.175, 0, 0.071);
  }

  // x, y and z locate a wrist. lift shapes the elbow and the final
  // three angles orient the hand independently of its sleeve.
  const paw = (x, y, z, lift, angle, tilt = 0, twist = 0) => ({ x, y, z, lift, angle, tilt, twist });
  const down = paw(0.796, 0.298, 0.265, 0.557, 3.21, 0.14, -2.34);
  const open = paw(1.025, 0.588, 0.655, 0.234, 0.875, 0.36, -0.11);
  const raised = paw(1.18, 1.136, 0.49, 0.26, 0.37);
  const poses = {
    idle: [down, down],
    greet: [down, raised],
    gesture: [open, open],
    listen: [down, paw(1.109, 1.026, 0.3, 0.28, -0.035, 0.02, -0.75)],
    hint: [open, paw(0.928, 0.658, 0.759, 0.37, 0.72, 0.15, -0.68)],
    celebrate: [raised, raised],
    speak: [down, open],
    think: [down, paw(0.507, 0.762, 0.865, 0.035, -1.15, -0.2, -2.31)],
  };
  const pose = [{ ...down }, { ...down }];
  let mood = '',
    age = 0,
    nextBlink = 2.75;
  return (state, time, dt, viseme, reduced, demonstrating) => {
    if (state !== mood) {
      age = 0;
      mood = state;
    }
    age += dt;
    const transition = reduced || dt === 0 ? 1 : 1 - Math.exp(-dt * 10);
    const advance = (a, b) => mix(a, b, transition);
    const animate = !reduced;
    const breath = animate ? sin(2.65 * time) * 0.012 : 0;
    const hop = animate && state === 'celebrate' ? 0.078 * abs(sin(age * 7.1)) * Math.exp(-age * 1.5) : 0;
    const thinking = state === 'think',
      attentive = state === 'listen',
      wave = state === 'greet';
    const joy = state === 'celebrate',
      talking = state === 'speak',
      hint = state === 'hint';
    const gesture = state === 'gesture' || demonstrating;
    const interaction = animate ? Math.exp(-age * 1.42) : 0;
    base.position.y = hop;
    contact.value = 0.41 - hop * 1.2;
    body.position.y = 0.45 + breath;
    body.rotation.z = advance(body.rotation.z, wave ? 0.05 : attentive ? -0.045 : breath * 0.36);
    head.rotation.z = advance(
      head.rotation.z,
      (thinking ? 0.142 : attentive ? -0.14 : wave ? 0.08 : hint ? -0.062 : 0) + breath * 0.59,
    );
    head.rotation.y = advance(
      head.rotation.y,
      (thinking ? -0.22 : wave ? -0.145 : attentive ? 0.11 : -0.04) + breath * 1.45,
    );
    head.rotation.x = advance(
      head.rotation.x,
      (thinking ? -0.09 : attentive ? 0.061 : 0) + breath * 0.72 + (talking ? viseme.open * 0.045 : 0),
    );
    head.position.y = 1.55 + breath;
    if (time > nextBlink + 0.175) nextBlink = time + 2.65 + Math.random() * 2.8;
    const blink = animate && time >= nextBlink ? sin((PI * (time - nextBlink)) / 0.175) : 0;
    eyes.forEach(({ s, eyeball, pupil, brow }, i) => {
      const smile = joy ? 0.77 : 1;
      eyeball.scale.y = smile * (1 - blink * 0.9);
      pupil.position.x = advance(pupil.position.x, thinking ? -0.02 : 0);
      pupil.position.y = advance(pupil.position.y, thinking ? 0.027 : 0);
      brow.position.y = advance(
        brow.position.y,
        0.26 + (attentive || hint ? s * 0.031 : joy ? 0.041 : 0) + breath * 0.9,
      );
      brow.rotation.z = advance(brow.rotation.z, s * (thinking ? 0.196 : hint ? -0.22 : 0));
      ears[i].rotation.z = -s * (0.35 + 0.12 * interaction * sin(age * 10));
      const target = (gesture ? poses.gesture : poses[state] || poses.idle)[i];
      for (const key in target) pose[i][key] = advance(pose[i][key], target[key]);
      const motion =
        wave && s > 0
          ? sin(age * 9.5) * interaction * 1.7
          : gesture
            ? sin(age * 6) * interaction * s * 0.6
            : joy
              ? sin(age * 10) * interaction * 0.45
              : 0;
      arms[i](pose[i], motion);
    });
    const out = animate && talking;
    lips.scale.x = out ? 1 - viseme.round * 0.49 : hint || attentive ? 0.85 : 1;
    lips.scale.y = out ? 0.2 + viseme.open * 1.12 : joy ? 1.18 : thinking ? 0.23 : wave ? 0.91 : 0.64;
    sparkles.visible = joy;
    sparkles.scale.setScalar(1 + breath * 2);
    sparkles.rotation.z = breath * 2;
  };
}
