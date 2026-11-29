import React, { useEffect, useLayoutEffect, useMemo, useState } from "react";
import { ThreeCanvas } from "@remotion/three";
import { useThree } from "@react-three/fiber";
import { cancelRender, continueRender, delayRender, staticFile } from "remotion";
import * as THREE from "three";
import { TL, clamp, easeInOut, easeOut, keys, lerp, prog } from "./theme";

/* The office, in metres: x right, y up, z towards the hallway. The desk is against the back
   wall (z = -2.5), the door in the front wall (z = 3), the window in the right wall (x = 3). */

const SCREEN_W = 0.64;
const SCREEN_H = 0.36;
const SCREEN_Y = 1.13;
const CENTER_Z = -2.25;
const FOV = 45;
// the distance at which the centre screen exactly fills the frame
const FILL = SCREEN_H / 2 / Math.tan(((FOV / 2) * Math.PI) / 180);

function useTexture(url: string): THREE.Texture | null {
  const [handle] = useState(() => delayRender(`texture ${url}`));
  const [tex, setTex] = useState<THREE.Texture | null>(null);
  useEffect(() => {
    new THREE.TextureLoader().load(
      url,
      (t) => {
        t.colorSpace = THREE.SRGBColorSpace;
        t.anisotropy = 8;
        setTex(t);
        continueRender(handle);
      },
      undefined,
      (e) => cancelRender(e),
    );
  }, [url, handle]);
  return tex;
}

/* A seeded random, so every frame (and every render worker) draws the same city and planks. */
function rand(seed: number) {
  let s = seed;
  return () => ((s = (s * 16807) % 2147483647) - 1) / 2147483646;
}

function canvasTexture(w: number, h: number, draw: (g: CanvasRenderingContext2D) => void, repeat?: [number, number]) {
  const c = document.createElement("canvas");
  c.width = w;
  c.height = h;
  draw(c.getContext("2d")!);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  if (repeat) {
    t.wrapS = t.wrapT = THREE.RepeatWrapping;
    t.repeat.set(...repeat);
  }
  return t;
}

function useProcedural() {
  return useMemo(() => {
    const r = rand(7);
    const night = canvasTexture(1024, 768, (g) => {
      const sky = g.createLinearGradient(0, 0, 0, 768);
      sky.addColorStop(0, "#050914");
      sky.addColorStop(0.7, "#0f1d3a");
      sky.addColorStop(1, "#1d2c4f");
      g.fillStyle = sky;
      g.fillRect(0, 0, 1024, 768);
      for (let i = 0; i < 120; i++) {
        g.fillStyle = `rgba(255,255,255,${0.3 + r() * 0.6})`;
        g.fillRect(r() * 1024, r() * 380, 1.5, 1.5);
      }
      g.fillStyle = "#f4f1e6";
      g.beginPath();
      g.arc(780, 150, 38, 0, Math.PI * 2);
      g.fill();
      let x = 0;
      while (x < 1024) {
        const w = 50 + r() * 90;
        const h = 160 + r() * 330;
        g.fillStyle = "#070a12";
        g.fillRect(x, 768 - h, w, h);
        for (let wy = 768 - h + 12; wy < 760; wy += 18)
          for (let wx = x + 8; wx < x + w - 8; wx += 14)
            if (r() < 0.35) {
              g.fillStyle = r() < 0.7 ? "rgba(255,196,110,0.85)" : "rgba(160,200,255,0.7)";
              g.fillRect(wx, wy, 6, 8);
            }
        x += w + 4;
      }
    });
    const floor = canvasTexture(
      512,
      512,
      (g) => {
        for (let i = 0; i < 8; i++) {
          const v = 40 + Math.floor(r() * 18);
          g.fillStyle = `rgb(${v + 22},${v + 8},${v - 6})`;
          g.fillRect(0, i * 64, 512, 62);
          g.fillStyle = "rgba(0,0,0,0.35)";
          g.fillRect(r() * 512, i * 64, 2, 64);
          for (let k = 0; k < 30; k++) {
            g.fillStyle = `rgba(0,0,0,${r() * 0.12})`;
            g.fillRect(r() * 512, i * 64 + r() * 60, 40 + r() * 120, 1);
          }
        }
      },
      [4, 6],
    );
    const art = canvasTexture(600, 800, (g) => {
      g.fillStyle = "#10241f";
      g.fillRect(0, 0, 600, 800);
      for (let i = 0; i < 9; i++) {
        g.strokeStyle = `rgba(52,211,153,${0.15 + i * 0.08})`;
        g.lineWidth = 10;
        g.beginPath();
        for (let x = 0; x <= 600; x += 10) g.lineTo(x, 260 + i * 38 + Math.sin(x / 70 + i * 0.7) * 50);
        g.stroke();
      }
    });
    return { night, floor, art };
  }, []);
}

/* ---------- the story's light, at time t ---------- */
function lightAt(t: number, outro: boolean) {
  const lamps = outro ? 1 : easeOut(prog(t, TL.intro.lampsOn, 0.8));
  const work = outro ? 1 : easeInOut(prog(t, TL.intro.monitorsOn[0], 1.0));
  const power = TL.intro.monitorsOn.map((at) => (outro ? 1 : easeOut(prog(t, at, 0.3))));
  return { lamps, work, power };
}

const warm = new THREE.Color("#ffad66");
const cool = new THREE.Color("#f3f6ff");
const floorWarm = new THREE.Color("#ff8a4c");

/* ---------- the camera's path ---------- */
type V3 = [number, number, number];
const PATH: { t: number; pos: V3; look: V3 }[] = [
  { t: 0.0, pos: [0, 1.62, 5.6], look: [0, 1.4, 0] },
  { t: 2.0, pos: [0, 1.62, 4.1], look: [0, 1.4, -1] },
  { t: 4.0, pos: [0.1, 1.63, 1.7], look: [0, 1.2, -2.2] },
  { t: 6.4, pos: [0.15, 1.63, 1.5], look: [0.25, 1.2, -2.2] },
  { t: 8.5, pos: [0.1, 1.63, 1.4], look: [-0.15, 1.15, -2.2] },
  { t: 11.0, pos: [0, 1.2, -0.95], look: [0, SCREEN_Y, CENTER_Z] },
  { t: 14.5, pos: [0, 1.19, -1.02], look: [0, SCREEN_Y, CENTER_Z] },
  { t: 16.5, pos: [0, SCREEN_Y, CENTER_Z + FILL], look: [0, SCREEN_Y, CENTER_Z] },
];

function cameraAt(t: number, outro: boolean, outroT: number): { pos: V3; look: V3 } {
  if (outro) {
    const k = easeInOut(prog(outroT, 0, 5.5));
    return { pos: [lerp(1.7, 1.15, k), lerp(1.75, 1.68, k), lerp(2.4, 1.85, k)], look: [lerp(-0.1, 0, k), 1.0, -2.1] };
  }
  const pos = [0, 1, 2].map((i) => keys(t, PATH.map((p) => [p.t, p.pos[i]] as [number, number]))) as V3;
  const look = [0, 1, 2].map((i) => keys(t, PATH.map((p) => [p.t, p.look[i]] as [number, number]))) as V3;
  // footsteps: a slight bob while walking
  const walking = (t > 2.0 && t < 4.0) || (t > 8.5 && t < 10.6);
  if (walking) {
    pos[1] += 0.018 * Math.sin(t * Math.PI * 4);
    pos[0] += 0.008 * Math.sin(t * Math.PI * 2);
  }
  return { pos, look };
}

const CameraRig: React.FC<{ t: number; outro: boolean; outroT: number }> = ({ t, outro, outroT }) => {
  const camera = useThree((s) => s.camera) as THREE.PerspectiveCamera;
  useLayoutEffect(() => {
    const { pos, look } = cameraAt(t, outro, outroT);
    camera.fov = FOV;
    camera.near = 0.02;
    camera.far = 60;
    camera.position.set(...pos);
    camera.lookAt(...look);
    camera.updateProjectionMatrix();
  }, [t, outro, outroT, camera]);
  return null;
};

/* ---------- furniture ---------- */
const Box: React.FC<{ p: V3; s: V3; c: string; r?: number; m?: number; rot?: V3; e?: string; ei?: number }> = ({ p, s, c, r = 0.8, m = 0, rot, e, ei = 0 }) => (
  <mesh position={p} rotation={rot} castShadow receiveShadow>
    <boxGeometry args={s} />
    <meshStandardMaterial color={c} roughness={r} metalness={m} emissive={e || "#000"} emissiveIntensity={ei} />
  </mesh>
);

const Monitor: React.FC<{ p: V3; ry: number; tex: THREE.Texture | null; power: number }> = ({ p, ry, tex, power }) => {
  const flash = power > 0 && power < 1 ? Math.sin(power * Math.PI) * 0.25 : 0;
  return (
    <group position={p} rotation={[0, ry, 0]}>
      <Box p={[0, 0, -0.018]} s={[SCREEN_W + 0.024, SCREEN_H + 0.024, 0.03]} c="#0b0c0f" r={0.35} />
      <mesh position={[0, 0, -0.002]}>
        <planeGeometry args={[SCREEN_W, SCREEN_H]} />
        <meshStandardMaterial color="#050608" roughness={0.12} metalness={0.2} />
      </mesh>
      {tex && power > 0 ? (
        <mesh position={[0, 0, 0]}>
          <planeGeometry args={[SCREEN_W, SCREEN_H]} />
          <meshBasicMaterial map={tex} transparent opacity={clamp(power)} color={new THREE.Color(1 + flash, 1 + flash, 1 + flash)} toneMapped={false} />
        </mesh>
      ) : null}
      <Box p={[0, -0.27, -0.06]} s={[0.05, 0.22, 0.04]} c="#1a1b1f" r={0.4} m={0.6} />
      <Box p={[0, -0.375, -0.06]} s={[0.24, 0.012, 0.17]} c="#1a1b1f" r={0.4} m={0.6} />
    </group>
  );
};

const Room: React.FC<{ tex: ReturnType<typeof useProcedural> }> = ({ tex }) => (
  <group>
    {/* floor, ceiling, walls */}
    <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0, 1.5]} receiveShadow>
      <planeGeometry args={[6, 9]} />
      <meshStandardMaterial map={tex.floor} roughness={0.7} />
    </mesh>
    <mesh rotation={[Math.PI / 2, 0, 0]} position={[0, 2.8, 1.5]}>
      <planeGeometry args={[6, 9]} />
      <meshStandardMaterial color="#1b1e24" roughness={1} />
    </mesh>
    <Box p={[0, 1.4, -2.55]} s={[6, 2.8, 0.1]} c="#262b33" r={0.95} />
    <Box p={[-3.05, 1.4, 0.25]} s={[0.1, 2.8, 5.7]} c="#2a2f38" r={0.95} />
    {/* right wall with the window */}
    <Box p={[3.05, 0.45, 0.25]} s={[0.1, 0.9, 5.7]} c="#2a2f38" r={0.95} />
    <Box p={[3.05, 2.5, 0.25]} s={[0.1, 0.6, 5.7]} c="#2a2f38" r={0.95} />
    <Box p={[3.05, 1.5, -1.8]} s={[0.1, 1.4, 1.6]} c="#2a2f38" r={0.95} />
    <Box p={[3.05, 1.5, 2.1]} s={[0.1, 1.4, 2.0]} c="#2a2f38" r={0.95} />
    <mesh position={[3.12, 1.5, 0.05]} rotation={[0, -Math.PI / 2, 0]}>
      <planeGeometry args={[2.0, 1.4]} />
      <meshBasicMaterial map={tex.night} toneMapped={false} color="#9aa6c0" />
    </mesh>
    <Box p={[3.0, 1.5, 0.05]} s={[0.06, 0.05, 2.0]} c="#15171b" />
    <Box p={[3.0, 0.82, 0.05]} s={[0.12, 0.04, 2.1]} c="#1b1d22" />
    {/* front wall with the doorway (x -0.45 to 0.45) */}
    <Box p={[-1.75, 1.4, 3.0]} s={[2.6, 2.8, 0.1]} c="#2a2f38" r={0.95} />
    <Box p={[1.75, 1.4, 3.0]} s={[2.6, 2.8, 0.1]} c="#2a2f38" r={0.95} />
    <Box p={[0, 2.45, 3.0]} s={[0.9, 0.7, 0.1]} c="#2a2f38" r={0.95} />
    {/* the hallway behind it */}
    <Box p={[-1.0, 1.3, 4.5]} s={[0.1, 2.6, 3.0]} c="#30343c" r={0.95} />
    <Box p={[1.0, 1.3, 4.5]} s={[0.1, 2.6, 3.0]} c="#30343c" r={0.95} />
    <Box p={[0, 2.6, 4.5]} s={[2.0, 0.05, 3.0]} c="#22252b" />
    {/* a rug, the art, a shelf with books, a plant */}
    <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.005, -0.9]} receiveShadow>
      <circleGeometry args={[1.3, 48]} />
      <meshStandardMaterial color="#1f2a2a" roughness={1} />
    </mesh>
    <mesh position={[-3.0, 1.6, -0.3]} rotation={[0, Math.PI / 2, 0]}>
      <planeGeometry args={[0.75, 1.0]} />
      <meshStandardMaterial map={tex.art} roughness={0.6} />
    </mesh>
    <Box p={[-2.99, 1.6, -0.3]} s={[0.02, 1.06, 0.81]} c="#0e0f12" />
    <group position={[-2.82, 0, 1.2]}>
      <Box p={[0, 0.9, 0]} s={[0.35, 1.8, 1.1]} c="#2b2219" r={0.7} />
      {[0.35, 0.8, 1.25].map((y, row) => (
        <group key={y}>
          <Box p={[0.05, y, 0]} s={[0.36, 0.025, 1.02]} c="#3a2d22" />
          {Array.from({ length: 9 }, (_, i) => (
            <Box key={i} p={[0.06, y + 0.13, -0.42 + i * 0.1 + (row % 2) * 0.03]} s={[0.22, 0.24 - ((i * 7 + row) % 4) * 0.025, 0.07]}
              c={["#5b3b3b", "#2f4b5c", "#6a5a3a", "#3c5a47", "#4a4a5e", "#7a4a2e"][(i + row * 2) % 6]} r={0.9} />
          ))}
        </group>
      ))}
    </group>
    <group position={[-2.5, 0, -2.1]}>
      <mesh position={[0, 0.2, 0]} castShadow>
        <cylinderGeometry args={[0.18, 0.14, 0.4, 24]} />
        <meshStandardMaterial color="#d8d2c6" roughness={0.8} />
      </mesh>
      {Array.from({ length: 9 }, (_, i) => (
        <mesh key={i} position={[Math.sin(i * 2.4) * 0.16, 0.65 + (i % 3) * 0.18, Math.cos(i * 2.4) * 0.16]} rotation={[Math.sin(i) * 0.6, i, Math.cos(i) * 0.6]} castShadow>
          <sphereGeometry args={[0.16, 12, 8]} />
          <meshStandardMaterial color={i % 2 ? "#2f6b3e" : "#3d7f4a"} roughness={0.85} />
        </mesh>
      ))}
    </group>
  </group>
);

const Desk: React.FC = () => (
  <group>
    <Box p={[0, 0.74, -2.1]} s={[2.9, 0.04, 0.8]} c="#4a3426" r={0.55} />
    {[-1.35, 1.35].map((x) => (
      <Box key={x} p={[x, 0.36, -2.1]} s={[0.05, 0.72, 0.7]} c="#141519" r={0.4} m={0.7} />
    ))}
    {/* keyboard, mouse, mug, speaker */}
    <Box p={[0, 0.775, -1.86]} s={[0.44, 0.022, 0.14]} c="#1c1e23" r={0.5} />
    <Box p={[0, 0.79, -1.86]} s={[0.41, 0.006, 0.11]} c="#2c2f36" r={0.6} />
    <mesh position={[0.34, 0.78, -1.86]} scale={[1, 0.5, 1.5]}>
      <sphereGeometry args={[0.035, 16, 12]} />
      <meshStandardMaterial color="#1c1e23" roughness={0.4} />
    </mesh>
    <mesh position={[-0.5, 0.81, -1.85]} castShadow>
      <cylinderGeometry args={[0.04, 0.036, 0.1, 20]} />
      <meshStandardMaterial color="#e9e4da" roughness={0.5} />
    </mesh>
    <Box p={[0.62, 0.84, -2.3]} s={[0.1, 0.18, 0.1]} c="#15161a" r={0.5} />
    {/* the chair */}
    <group position={[0.85, 0, -1.2]} rotation={[0, -0.8, 0]}>
      <Box p={[0, 0.5, 0]} s={[0.5, 0.08, 0.48]} c="#1b1c20" r={0.9} />
      <Box p={[0, 0.88, 0.24]} s={[0.48, 0.66, 0.06]} c="#1b1c20" r={0.9} rot={[-0.12, 0, 0]} />
      <Box p={[0, 0.27, 0]} s={[0.05, 0.42, 0.05]} c="#2c2d33" m={0.7} r={0.3} />
      <Box p={[0, 0.05, 0]} s={[0.55, 0.04, 0.06]} c="#2c2d33" m={0.7} r={0.3} />
      <Box p={[0, 0.05, 0]} s={[0.06, 0.04, 0.55]} c="#2c2d33" m={0.7} r={0.3} />
    </group>
  </group>
);

const DeskLamp: React.FC<{ on: number; color: THREE.Color }> = ({ on, color }) => {
  const [target] = useState(() => new THREE.Object3D());
  return (
  <group position={[-1.42, 0.76, -2.25]}>
    <primitive object={target} position={[0.25, -0.76, 0.5]} />
    <mesh position={[0, 0.01, 0]}>
      <cylinderGeometry args={[0.08, 0.09, 0.02, 24]} />
      <meshStandardMaterial color="#1d1e22" metalness={0.6} roughness={0.3} />
    </mesh>
    <Box p={[0.06, 0.2, 0.02]} s={[0.018, 0.4, 0.018]} c="#1d1e22" m={0.6} r={0.3} rot={[0, 0, -0.3]} />
    <Box p={[0.17, 0.42, 0.06]} s={[0.018, 0.018, 0.25]} c="#1d1e22" m={0.6} r={0.3} rot={[0.5, 0.4, 0]} />
    <mesh position={[0.24, 0.42, 0.16]} rotation={[0.5, 0, -0.2]}>
      <coneGeometry args={[0.075, 0.12, 24, 1, true]} />
      <meshStandardMaterial color="#202227" side={THREE.DoubleSide} metalness={0.5} roughness={0.4} emissive={color} emissiveIntensity={on * 0.15} />
    </mesh>
    <mesh position={[0.235, 0.385, 0.175]}>
      <sphereGeometry args={[0.03, 16, 12]} />
      <meshBasicMaterial color={color.clone().multiplyScalar(0.2 + on * 1.6)} toneMapped={false} />
    </mesh>
    <spotLight position={[0.235, 0.39, 0.18]} angle={0.95} penumbra={0.7} intensity={on * 16} distance={6} decay={1.5} color={color} castShadow
      target={target} shadow-mapSize-width={1024} shadow-mapSize-height={1024} />
    <pointLight position={[0.235, 0.45, 0.18]} intensity={on * 1.4} distance={4} decay={1.4} color={color} />
  </group>
  );
};

const FloorLamp: React.FC<{ on: number; color: THREE.Color }> = ({ on, color }) => (
  <group position={[2.45, 0, -2.0]}>
    <mesh position={[0, 0.015, 0]}>
      <cylinderGeometry args={[0.16, 0.18, 0.03, 24]} />
      <meshStandardMaterial color="#1d1e22" metalness={0.6} roughness={0.3} />
    </mesh>
    <Box p={[0, 0.8, 0]} s={[0.025, 1.6, 0.025]} c="#1d1e22" m={0.6} r={0.3} />
    <mesh position={[0, 1.66, 0]}>
      <sphereGeometry args={[0.14, 32, 24]} />
      <meshStandardMaterial color="#e8e2d6" roughness={0.6} emissive={color} emissiveIntensity={0.05 + on * 1.6} toneMapped={false} />
    </mesh>
    <pointLight position={[0, 1.66, 0]} intensity={on * 14} distance={8} decay={1.4} color={color} />
  </group>
);

/* ---------- the scene ---------- */
export const Office3D: React.FC<{ t: number; outro?: boolean; outroT?: number; width: number; height: number }> = ({ t, outro = false, outroT = 0, width, height }) => {
  const tex = useProcedural();
  const editor = useTexture(staticFile("footage/screen_editor/0000.jpg"));
  const home = useTexture(staticFile("footage/home/0000.jpg"));
  const music = useTexture(staticFile("footage/screen_music/0000.jpg"));
  const { lamps, work, power } = lightAt(t, outro);
  const heard = outro ? 0 : Math.sin(Math.PI * prog(t, 4.9, 1.6)) * (1 - work);
  const bar = Math.max(work, 0.55 * heard);
  const lampColor = warm.clone().lerp(cool, work);
  const floorColor = floorWarm.clone().lerp(cool, work);
  const door = outro ? 1 : easeInOut(prog(t, TL.intro.doorOpen[0], TL.intro.doorOpen[1] - TL.intro.doorOpen[0]));

  return (
    <ThreeCanvas width={width} height={height} camera={{ fov: FOV, near: 0.02, far: 60, position: [0, 1.6, 5] }}
      gl={{ antialias: true, toneMapping: THREE.ACESFilmicToneMapping, outputColorSpace: THREE.SRGBColorSpace }} shadows
      style={{ background: "#000" }}>
      <CameraRig t={t} outro={outro} outroT={outroT} />
      <color attach="background" args={["#020306"]} />
      <ambientLight intensity={0.05 + 0.4 * lamps + 0.25 * work} color={work > 0.5 ? "#dfe6f2" : "#8a96b8"} />
      <hemisphereLight args={["#6b7fb8", "#1a1410", 0.6 * (1 - 0.5 * lamps)]} />
      {/* moonlight through the window */}
      <directionalLight position={[5, 2.4, 0.3]} intensity={2.4 * (1 - 0.6 * lamps)} color="#7d97ff" />
      {/* the hallway's light, behind us */}
      <pointLight position={[0, 2.35, 4.6]} intensity={9} distance={5} decay={1.4} color="#ffcf9a" />
      <pointLight position={[0.3, 1.6, 3.6]} intensity={2.5 * (1 - prog(t, 2.5, 1.5)) * (outro ? 0 : 1)} distance={2.5} decay={1.5} color="#ffd9b0" />
      <Room tex={tex} />
      {/* the door swings inward on its left hinge */}
      <group position={[-0.45, 0, 3.0]} rotation={[0, -door * 1.75, 0]}>
        <Box p={[0.45, 1.05, 0]} s={[0.88, 2.08, 0.045]} c="#5f4f44" r={0.6} />
        <Box p={[0.8, 1.0, -0.04]} s={[0.1, 0.02, 0.03]} c="#bfbfbf" m={0.9} r={0.2} />
        <Box p={[0.8, 1.0, 0.04]} s={[0.1, 0.02, 0.03]} c="#bfbfbf" m={0.9} r={0.2} />
      </group>
      <Desk />
      <Monitor p={[-0.71, SCREEN_Y, -2.12]} ry={0.42} tex={editor} power={power[1]} />
      <Monitor p={[0, SCREEN_Y, CENTER_Z]} ry={0} tex={home} power={power[0]} />
      <Monitor p={[0.71, SCREEN_Y, -2.12]} ry={-0.42} tex={music} power={power[2]} />
      {/* the monitors light the desk; a teal light bar glows behind them in work mode */}
      <pointLight position={[0, 1.1, -1.7]} intensity={1.4 * power[0]} distance={2.5} decay={1.5} color="#cfe6ff" />
      <mesh position={[0, 1.13, -2.47]}>
        <boxGeometry args={[1.7, 0.03, 0.02]} />
        <meshBasicMaterial color={new THREE.Color("#2dd4bf").multiplyScalar(1.6 * bar)} toneMapped={false} />
      </mesh>
      <pointLight position={[0, 1.15, -2.42]} intensity={bar * 6} distance={2.8} decay={1.3} color="#2dd4bf" />
      <DeskLamp on={lamps} color={lampColor} />
      <FloorLamp on={lamps} color={floorColor} />
    </ThreeCanvas>
  );
};

export const SCREEN_FILL_DISTANCE = FILL;
