import React, { useMemo } from "react";
import { ThreeCanvas } from "@remotion/three";
import { useThree } from "@react-three/fiber";
import * as THREE from "three";

/* 16,000 points that are, by turns: an ocean of sound (a rolling field), the listening ring,
   one point (everything sucked in), and Abdoh's logo. All motion happens in the vertex shader,
   driven by a few numbers per frame, so every frame is a pure function of its inputs. */

const COLS = 200;
const ROWS = 80;
const N = COLS * ROWS;

export type ParticleState = {
  t: number;
  amp: number; // voice loudness: the ring wobbles with it
  ripple: number; // rings running out over the field
  ring: number; // 0 field .. 1 ring
  ringR: number;
  logo: number; // 0 .. 1 assembled logo
  burst: number; // how far the points arc out on their way
  collapse: number; // 0 .. 1 all at the centre
  size: number;
  opacity: number;
  logoY: number;
  cam: [number, number, number];
  look: [number, number, number];
  fov?: number;
};

function rand(seed: number) {
  let s = seed;
  return () => ((s = (s * 16807) % 2147483647) - 1) / 2147483646;
}

/* A point on the logo's strokes (24-unit view box, like the SVG), with the stroke's thickness. */
function logoPoint(r: () => number): [number, number] {
  const u = r();
  if (u < 0.68) {
    // the two legs: (3.2, 21.5) -> (12, 2.5) -> (20.8, 21.5), stroke 3.7
    const leg = u < 0.34;
    const k = r();
    const [x0, y0, x1, y1] = leg ? [3.2, 21.5, 12, 2.5] : [12, 2.5, 20.8, 21.5];
    const x = x0 + (x1 - x0) * k;
    const y = y0 + (y1 - y0) * k;
    const len = Math.hypot(x1 - x0, y1 - y0);
    const nx = -(y1 - y0) / len;
    const ny = (x1 - x0) / len;
    const off = (r() - 0.5) * 3.4;
    return [x + nx * off, y + ny * off];
  }
  // the wave: two quadratic curves, stroke 2.3
  const second = r() < 0.5;
  const k = r();
  const [p0, c, p1] = second ? [[12, 15.6], [14.7, 19.4], [17.4, 15.6]] : [[6.6, 15.6], [9.3, 11.8], [12, 15.6]];
  const x = (1 - k) ** 2 * p0[0] + 2 * (1 - k) * k * c[0] + k * k * p1[0];
  const y = (1 - k) ** 2 * p0[1] + 2 * (1 - k) * k * c[1] + k * k * p1[1];
  const dx = 2 * (1 - k) * (c[0] - p0[0]) + 2 * k * (p1[0] - c[0]);
  const dy = 2 * (1 - k) * (c[1] - p0[1]) + 2 * k * (p1[1] - c[1]);
  const len = Math.hypot(dx, dy) || 1;
  const off = (r() - 0.5) * 2.0;
  return [x - (dy / len) * off, y + (dx / len) * off];
}

const VERT = /* glsl */ `
attribute vec3 aGrid;
attribute vec3 aLogo;
attribute vec3 aRing;
attribute vec3 aDir;
attribute float aRand;
uniform float uT, uAmp, uRipple, uRing, uRingR, uLogo, uBurst, uCollapse, uSize, uLogoY;
varying float vGlow;
varying float vFade;

float wave(vec2 p) {
  float d = length(p - vec2(0.0, -18.0));
  float h = sin(p.x * 0.22 + uT * 0.9) * 0.55 + sin(p.y * 0.29 - uT * 0.7) * 0.45 + sin((p.x + p.y) * 0.11 + uT * 0.45) * 0.7;
  h += sin(d * 0.9 - uT * 5.0) * exp(-d * 0.05) * uRipple * 1.6;
  return h;
}

void main() {
  vec3 f = vec3(aGrid.x, -3.0 + wave(aGrid.xz), aGrid.z);
  float ang = atan(aRing.y, aRing.x);
  float wob = 1.0 + uAmp * 0.22 * sin(ang * 9.0 + uT * 14.0) * sin(ang * 4.0 - uT * 6.0) + 0.015 * sin(uT * 3.0 + aRand * 40.0);
  vec3 r = vec3(aRing.xy * uRingR * wob, aRing.z);
  float kr = smoothstep(0.0, 1.0, clamp(uRing * 1.5 - aRand * 0.5, 0.0, 1.0));
  vec3 p = mix(f, r, kr);
  float kl = smoothstep(0.0, 1.0, clamp(uLogo * 1.6 - aRand * 0.6, 0.0, 1.0));
  vec3 lg = aLogo + vec3(0.0, uLogoY, 0.0) + aDir * 0.03 * sin(uT * 2.0 + aRand * 30.0);
  p = mix(p, lg, kl) + aDir * sin(kl * 3.14159) * uBurst;
  float kc = smoothstep(0.0, 1.0, clamp(uCollapse * 1.4 - aRand * 0.4, 0.0, 1.0));
  p = mix(p, vec3(0.0, uLogoY * kl, 0.0), kc) + aDir * sin(kc * 3.14159) * uBurst * 0.6;
  vec4 mv = modelViewMatrix * vec4(p, 1.0);
  gl_Position = projectionMatrix * mv;
  float h = (f.y + 3.0) / 3.0;
  vGlow = mix(clamp(0.4 + h * 0.45, 0.0, 1.0), 1.0, max(kr, kl));
  vFade = clamp(1.0 - (-mv.z - 18.0) / 70.0, 0.0, 1.0) * (0.6 + 0.4 * aRand);
  gl_PointSize = uSize * (0.55 + aRand * 0.9) * (1.0 + kl * 0.25) * 60.0 / max(0.5, -mv.z);
}
`;

const FRAG = /* glsl */ `
uniform float uOpacity;
varying float vGlow;
varying float vFade;
void main() {
  float d = length(gl_PointCoord - 0.5);
  float a = smoothstep(0.5, 0.0, d);
  a *= a;
  vec3 deep = vec3(0.05, 0.59, 0.41);
  vec3 teal = vec3(0.18, 0.83, 0.75);
  vec3 white = vec3(0.86, 1.0, 0.95);
  vec3 c = mix(deep, teal, smoothstep(0.0, 0.6, vGlow));
  c = mix(c, white, smoothstep(0.6, 1.0, vGlow));
  gl_FragColor = vec4(c, a * vFade * uOpacity);
}
`;

function useCloud() {
  return useMemo(() => {
    const r = rand(42);
    const grid = new Float32Array(N * 3);
    const logo = new Float32Array(N * 3);
    const ring = new Float32Array(N * 3);
    const dir = new Float32Array(N * 3);
    const rnd = new Float32Array(N);
    const S = 0.2;
    for (let i = 0; i < N; i++) {
      const cx = i % COLS;
      const cz = Math.floor(i / COLS);
      grid[i * 3] = (cx / (COLS - 1) - 0.5) * 90 + (r() - 0.5) * 0.3;
      grid[i * 3 + 1] = 0;
      grid[i * 3 + 2] = -cz * 0.75 + 6 + (r() - 0.5) * 0.3;
      const [lx, ly] = logoPoint(r);
      logo[i * 3] = (lx - 12) * S;
      logo[i * 3 + 1] = (12 - ly) * S;
      logo[i * 3 + 2] = (r() - 0.5) * 0.12;
      const a = r() * Math.PI * 2;
      const th = 1 + (r() - 0.5) * 0.06 * (r() < 0.85 ? 1 : 5);
      ring[i * 3] = Math.cos(a) * th;
      ring[i * 3 + 1] = Math.sin(a) * th;
      ring[i * 3 + 2] = (r() - 0.5) * 0.08;
      const u = r() * 2 - 1;
      const phi = r() * Math.PI * 2;
      const s = Math.sqrt(1 - u * u);
      const m = 2 + r() * 6;
      dir[i * 3] = Math.cos(phi) * s * m;
      dir[i * 3 + 1] = Math.sin(phi) * s * m;
      dir[i * 3 + 2] = u * m;
      rnd[i] = r();
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(grid, 3)); // three needs one; the shader ignores it
    g.setAttribute("aGrid", new THREE.BufferAttribute(grid, 3));
    g.setAttribute("aLogo", new THREE.BufferAttribute(logo, 3));
    g.setAttribute("aRing", new THREE.BufferAttribute(ring, 3));
    g.setAttribute("aDir", new THREE.BufferAttribute(dir, 3));
    g.setAttribute("aRand", new THREE.BufferAttribute(rnd, 1));
    g.boundingSphere = new THREE.Sphere(new THREE.Vector3(), 1e4);
    const m = new THREE.ShaderMaterial({
      vertexShader: VERT,
      fragmentShader: FRAG,
      transparent: true,
      depthWrite: false,
      depthTest: false,
      blending: THREE.AdditiveBlending,
      uniforms: Object.fromEntries(
        ["uT", "uAmp", "uRipple", "uRing", "uRingR", "uLogo", "uBurst", "uCollapse", "uSize", "uLogoY", "uOpacity"].map((k) => [k, { value: 0 }]),
      ),
    });
    return { g, m };
  }, []);
}

const Rig: React.FC<{ s: ParticleState }> = ({ s }) => {
  const camera = useThree((st) => st.camera) as THREE.PerspectiveCamera;
  camera.position.set(...s.cam);
  camera.lookAt(...s.look);
  if (s.fov && camera.fov !== s.fov) {
    camera.fov = s.fov;
    camera.updateProjectionMatrix();
  }
  return null;
};

export const Particles: React.FC<{ s: ParticleState; width: number; height: number }> = ({ s, width, height }) => {
  const { g, m } = useCloud();
  const u = m.uniforms;
  u.uT.value = s.t;
  u.uAmp.value = s.amp;
  u.uRipple.value = s.ripple;
  u.uRing.value = s.ring;
  u.uRingR.value = s.ringR;
  u.uLogo.value = s.logo;
  u.uBurst.value = s.burst;
  u.uCollapse.value = s.collapse;
  u.uSize.value = s.size;
  u.uLogoY.value = s.logoY;
  u.uOpacity.value = s.opacity;
  return (
    <ThreeCanvas width={width} height={height} camera={{ fov: 40, near: 0.05, far: 200, position: [0, 0, 9] }}
      gl={{ antialias: true, alpha: true, toneMapping: THREE.NoToneMapping }} style={{ background: "transparent" }}>
      <Rig s={s} />
      <points geometry={g} material={m} frustumCulled={false} />
    </ThreeCanvas>
  );
};
