"use client";

import * as React from "react";
import * as THREE from "three";
import { useFrame, useThree } from "@react-three/fiber";
import { EffectComposer, Bloom } from "@react-three/postprocessing";
import type { RenderTier } from "@/lib/device-capabilities";
import type { ScrollSceneState } from "./scene-state";
import {
  basinFragmentShader,
  basinVertexShader,
  qubitParticleFragmentShader,
  qubitParticleVertexShader,
  riverFragmentShader,
  riverVertexShader,
  terrainFragmentShader,
  terrainVertexShader,
} from "./shaders/water-flow-shader";

/**
 * Deterministic Andhra Pradesh stylized topography:
 * West/Northwest = Deccan plateau & Eastern Ghats foothills
 * East/Southeast = Bay of Bengal coastline + Krishna & Godavari deltas
 */
function sampleAPElevation(x: number, z: number): number {
  const coastX = 2.15 - z * 0.56 + Math.sin(z * 0.55) * 0.48;
  const godavariDelta = Math.exp(-Math.pow(z + 2.25, 2) / 1.45) * 0.95;
  const krishnaDelta = Math.exp(-Math.pow(z - 1.35, 2) / 1.35) * 0.82;

  const adjustedCoast = coastX + godavariDelta + krishnaDelta;
  const inlandDist = adjustedCoast - x;

  if (inlandDist < 0) {
    return Math.max(-0.85, inlandDist * 0.16);
  }

  let elevation = Math.min(1.55, Math.pow(inlandDist * 0.24, 1.18));

  elevation +=
    Math.exp(-Math.pow(x + 2.6, 2) / 3.8) *
    (0.32 + 0.14 * Math.sin(z * 1.15) * Math.cos(x * 0.7));

  const godavariZ = -3.4 + (x + 2.0) * 0.23;
  const gDist = Math.abs(z - godavariZ);
  if (x > -6.8 && x < 4.2) {
    elevation -= Math.exp(-(gDist * gDist) / 0.55) * 0.24;
  }

  const krishnaZ = 1.35 - (x + 1.5) * 0.08;
  const kDist = Math.abs(z - krishnaZ);
  if (x > -7.2 && x < 2.8) {
    elevation -= Math.exp(-(kDist * kDist) / 0.55) * 0.22;
  }

  return Math.max(0.02, elevation);
}

interface NetworkNodeDef {
  id: string;
  position: [number, number, number];
  kind: "reservoir" | "junction" | "mandal" | "village" | "tail";
  delay: number;
}

const NETWORK_NODES: NetworkNodeDef[] = [
  { id: "godavari-res", position: [-2.1, 0.28, -3.55], kind: "reservoir", delay: 0.05 },
  { id: "krishna-res", position: [-2.65, 0.34, 1.45], kind: "reservoir", delay: 0.08 },
  { id: "polavaram-hub", position: [0.35, 0.16, -2.8], kind: "junction", delay: 0.24 },
  { id: "prakasam-hub", position: [0.45, 0.15, 1.25], kind: "junction", delay: 0.28 },
  { id: "mandal-east", position: [2.25, 0.12, -2.1], kind: "mandal", delay: 0.45 },
  { id: "mandal-central", position: [1.3, 0.13, 2.35], kind: "mandal", delay: 0.52 },
  { id: "village-head", position: [1.05, 0.12, 1.75], kind: "village", delay: 0.64 },
  { id: "village-mid", position: [1.55, 0.11, 3.05], kind: "village", delay: 0.76 },
  { id: "village-tail", position: [0.92, 0.11, 4.45], kind: "tail", delay: 0.88 },
];

function buildTerrainGeometry(segments: number): THREE.PlaneGeometry {
  const geo = new THREE.PlaneGeometry(24, 22, segments, segments);
  const pos = geo.attributes.position as THREE.BufferAttribute;
  for (let i = 0; i < pos.count; i += 1) {
    const px = pos.getX(i);
    const py = pos.getY(i);
    const worldZ = -py;
    const elev = sampleAPElevation(px, worldZ);
    pos.setZ(i, elev);
  }
  geo.computeVertexNormals();
  return geo;
}

function buildRiverCurve(points: [number, number][], lift = 0.07): THREE.CatmullRomCurve3 {
  const vecs = points.map(([x, z]) => {
    const y = Math.max(0.03, sampleAPElevation(x, z)) + lift;
    return new THREE.Vector3(x, y, z);
  });
  return new THREE.CatmullRomCurve3(vecs, false, "catmullrom", 0.5);
}

interface WaterWorldSceneProps {
  tier: Exclude<RenderTier, "fallback">;
  sceneStateRef: React.MutableRefObject<ScrollSceneState>;
}

export function WaterWorldScene({ tier, sceneStateRef }: WaterWorldSceneProps) {
  const { gl, setDpr } = useThree();
  const isHigh = tier === "high";
  const slowFramesRef = React.useRef(0);
  const dprDowngradedRef = React.useRef(false);

  const quantumGroupRef = React.useRef<THREE.Group | null>(null);
  const outerRingRef = React.useRef<THREE.Mesh | null>(null);
  const midRingRef = React.useRef<THREE.Mesh | null>(null);
  const innerCoreRef = React.useRef<THREE.Mesh | null>(null);
  const networkGroupRef = React.useRef<THREE.Group | null>(null);

  const terrainMatRef = React.useRef<THREE.ShaderMaterial | null>(null);
  const riverMainMatRef = React.useRef<THREE.ShaderMaterial | null>(null);
  const krishnaMatRef = React.useRef<THREE.ShaderMaterial | null>(null);
  const transferMatRef = React.useRef<THREE.ShaderMaterial | null>(null);
  const canalMatRef = React.useRef<THREE.ShaderMaterial | null>(null);
  const basinMatRef = React.useRef<THREE.ShaderMaterial | null>(null);
  const basinMat2Ref = React.useRef<THREE.ShaderMaterial | null>(null);
  const particleMatRef = React.useRef<THREE.ShaderMaterial | null>(null);

  const rigVectorsRef = React.useRef({
    desiredCamPos: new THREE.Vector3(),
    desiredLookAt: new THREE.Vector3(),
    currentLookAt: new THREE.Vector3(0.4, 0.2, -0.3),
  });

  const terrainGeometry = React.useMemo(
    () => buildTerrainGeometry(isHigh ? 120 : 60),
    [isHigh]
  );

  const riverMeshes = React.useMemo(() => {
    const godavariCurve = buildRiverCurve([
      [-6.8, -4.5],
      [-4.4, -4.0],
      [-2.1, -3.55],
      [0.35, -2.8],
      [2.25, -2.1],
      [3.75, -1.95],
    ]);

    const krishnaCurve = buildRiverCurve([
      [-7.2, 2.05],
      [-4.9, 1.72],
      [-2.65, 1.45],
      [-0.8, 1.32],
      [0.45, 1.25],
      [2.2, 1.38],
    ]);

    const transferCurve = buildRiverCurve(
      [
        [0.35, -2.8],
        [-0.15, -1.55],
        [-0.1, -0.15],
        [0.45, 1.25],
      ],
      0.085
    );

    const headToTailCanal = buildRiverCurve(
      [
        [0.45, 1.25],
        [1.05, 1.75],
        [1.3, 2.35],
        [1.55, 3.05],
        [0.92, 4.45],
      ],
      0.085
    );

    const segs = isHigh ? 80 : 44;
    return {
      godavari: new THREE.TubeGeometry(godavariCurve, segs, 0.085, 8, false),
      krishna: new THREE.TubeGeometry(krishnaCurve, segs, 0.082, 8, false),
      transfer: new THREE.TubeGeometry(transferCurve, Math.floor(segs * 0.7), 0.052, 8, false),
      canal: new THREE.TubeGeometry(headToTailCanal, Math.floor(segs * 0.8), 0.058, 8, false),
    };
  }, [isHigh]);

  const particleGeo = React.useMemo(() => {
    const count = isHigh ? 380 : 120;
    const positions = new Float32Array(count * 3);
    const scales = new Float32Array(count);
    const phases = new Float32Array(count);
    const kinds = new Float32Array(count);

    for (let i = 0; i < count; i += 1) {
      const s1 = Math.sin(i * 12.9898) * 43758.5453;
      const r1 = s1 - Math.floor(s1);
      const s2 = Math.sin(i * 78.233 + 1.3) * 19341.123;
      const r2 = s2 - Math.floor(s2);
      const s3 = Math.sin(i * 45.164 + 7.7) * 91431.71;
      const r3 = s3 - Math.floor(s3);

      positions[i * 3] = (r1 - 0.5) * 12.0;
      positions[i * 3 + 1] = 0.25 + r2 * 2.2;
      positions[i * 3 + 2] = (r3 - 0.5) * 11.0;

      scales[i] = 0.65 + (i % 5) * 0.22;
      phases[i] = r2;
      kinds[i] = r3;
    }

    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    geo.setAttribute("aScale", new THREE.BufferAttribute(scales, 1));
    geo.setAttribute("aPhase", new THREE.BufferAttribute(phases, 1));
    geo.setAttribute("aKind", new THREE.BufferAttribute(kinds, 1));
    return geo;
  }, [isHigh]);

  const shaderArgs = React.useMemo(() => {
    const pixelRatio = Math.min(gl.getPixelRatio(), 2);
    return {
      terrain: {
        vertexShader: terrainVertexShader,
        fragmentShader: terrainFragmentShader,
        transparent: true,
        uniforms: {
          uTime: { value: 0 },
          uNetworkGlow: { value: 0 },
        },
      },
      riverMain: {
        vertexShader: riverVertexShader,
        fragmentShader: riverFragmentShader,
        transparent: true,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
        uniforms: {
          uTime: { value: 0 },
          uFlowSpeed: { value: 1.55 },
          uAttenuation: { value: 0 },
          uPulseBoost: { value: 0 },
          uHeadColor: { value: new THREE.Color("#2DE2E6") },
          uTailColor: { value: new THREE.Color("#0FA3B1") },
          uDeficitColor: { value: new THREE.Color("#FFB454") },
        },
      },
      canal: {
        vertexShader: riverVertexShader,
        fragmentShader: riverFragmentShader,
        transparent: true,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
        uniforms: {
          uTime: { value: 0 },
          uFlowSpeed: { value: 1.85 },
          uAttenuation: { value: 0.25 },
          uPulseBoost: { value: 0.1 },
          uHeadColor: { value: new THREE.Color("#2DE2E6") },
          uTailColor: { value: new THREE.Color("#7BD389") },
          uDeficitColor: { value: new THREE.Color("#FFB454") },
        },
      },
      basin: {
        vertexShader: basinVertexShader,
        fragmentShader: basinFragmentShader,
        transparent: true,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
        uniforms: {
          uTime: { value: 0 },
          uColor: { value: new THREE.Color("#2DE2E6") },
          uIntensity: { value: 1.15 },
        },
      },
      particles: {
        vertexShader: qubitParticleVertexShader,
        fragmentShader: qubitParticleFragmentShader,
        transparent: true,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
        uniforms: {
          uTime: { value: 0 },
          uPixelRatio: { value: pixelRatio },
          uMouseX: { value: 0 },
          uMouseY: { value: 0 },
          uScrollProgress: { value: 0 },
        },
      },
    };
  }, [gl]);

  React.useEffect(() => {
    return () => {
      terrainGeometry.dispose();
      riverMeshes.godavari.dispose();
      riverMeshes.krishna.dispose();
      riverMeshes.transfer.dispose();
      riverMeshes.canal.dispose();
      particleGeo.dispose();
    };
  }, [terrainGeometry, riverMeshes, particleGeo]);

  useFrame((state, delta) => {
    if (!dprDowngradedRef.current && delta > 0.045) {
      slowFramesRef.current += 1;
      if (slowFramesRef.current >= 18) {
        dprDowngradedRef.current = true;
        setDpr(1);
      }
    } else if (delta <= 0.035 && slowFramesRef.current > 0) {
      slowFramesRef.current = 0;
    }
    const dt = Math.min(delta, 0.05);
    const t = state.clock.getElapsedTime();
    const { progress, pointerX, pointerY } = sceneStateRef.current;

    const problemWeight =
      THREE.MathUtils.smoothstep(progress, 0.08, 0.2) *
      (1 - THREE.MathUtils.smoothstep(progress, 0.3, 0.42));

    const networkWeight =
      THREE.MathUtils.smoothstep(progress, 0.26, 0.38) *
      (1 - THREE.MathUtils.smoothstep(progress, 0.48, 0.6));

    const intelligenceWeight =
      THREE.MathUtils.smoothstep(progress, 0.44, 0.56) *
      (1 - THREE.MathUtils.smoothstep(progress, 0.68, 0.8));

    if (terrainMatRef.current) {
      terrainMatRef.current.uniforms.uTime.value = t;
      terrainMatRef.current.uniforms.uNetworkGlow.value = networkWeight;
    }
    if (riverMainMatRef.current) {
      riverMainMatRef.current.uniforms.uTime.value = t;
      riverMainMatRef.current.uniforms.uPulseBoost.value = networkWeight * 0.75;
    }
    if (krishnaMatRef.current) {
      krishnaMatRef.current.uniforms.uTime.value = t;
      krishnaMatRef.current.uniforms.uPulseBoost.value = networkWeight * 0.75;
    }
    if (transferMatRef.current) {
      transferMatRef.current.uniforms.uTime.value = t;
      transferMatRef.current.uniforms.uPulseBoost.value = networkWeight * 0.85;
    }
    if (canalMatRef.current) {
      canalMatRef.current.uniforms.uTime.value = t;
      canalMatRef.current.uniforms.uAttenuation.value = 0.2 + problemWeight * 0.85;
      canalMatRef.current.uniforms.uPulseBoost.value = networkWeight * 0.85;
    }
    if (basinMatRef.current) {
      basinMatRef.current.uniforms.uTime.value = t;
    }
    if (basinMat2Ref.current) {
      basinMat2Ref.current.uniforms.uTime.value = t + 0.8;
    }
    if (particleMatRef.current) {
      particleMatRef.current.uniforms.uTime.value = t;
      particleMatRef.current.uniforms.uMouseX.value = THREE.MathUtils.lerp(
        particleMatRef.current.uniforms.uMouseX.value,
        pointerX,
        0.08
      );
      particleMatRef.current.uniforms.uMouseY.value = THREE.MathUtils.lerp(
        particleMatRef.current.uniforms.uMouseY.value,
        pointerY,
        0.08
      );
      particleMatRef.current.uniforms.uScrollProgress.value = progress;
    }

    const { desiredCamPos, desiredLookAt, currentLookAt } = rigVectorsRef.current;
    const driftX = Math.sin(t * 0.18) * 0.35 + pointerX * 0.55;
    const driftY = Math.cos(t * 0.14) * 0.18 - pointerY * 0.32;

    if (progress < 0.16) {
      const f = THREE.MathUtils.smoothstep(progress, 0.0, 0.16);
      desiredCamPos.set(
        THREE.MathUtils.lerp(4.4, 2.5, f) + driftX,
        THREE.MathUtils.lerp(4.8, 2.35, f) + driftY,
        THREE.MathUtils.lerp(6.4, 5.2, f)
      );
      desiredLookAt.set(
        THREE.MathUtils.lerp(0.2, 0.95, f),
        0.2,
        THREE.MathUtils.lerp(-0.35, 2.8, f)
      );
    } else if (progress < 0.34) {
      const f = THREE.MathUtils.smoothstep(progress, 0.16, 0.34);
      desiredCamPos.set(
        THREE.MathUtils.lerp(2.5, 0.4, f) + driftX * 0.7,
        THREE.MathUtils.lerp(2.35, 6.2, f) + driftY * 0.5,
        THREE.MathUtils.lerp(5.2, 3.8, f)
      );
      desiredLookAt.set(
        THREE.MathUtils.lerp(0.95, 0.15, f),
        0.2,
        THREE.MathUtils.lerp(2.8, -0.35, f)
      );
    } else if (progress < 0.52) {
      const f = THREE.MathUtils.smoothstep(progress, 0.34, 0.52);
      desiredCamPos.set(
        THREE.MathUtils.lerp(0.4, -0.6, f) + driftX * 0.65,
        THREE.MathUtils.lerp(6.2, 3.25, f) + driftY * 0.5,
        THREE.MathUtils.lerp(3.8, 3.3, f)
      );
      desiredLookAt.set(
        THREE.MathUtils.lerp(0.15, 0.0, f),
        THREE.MathUtils.lerp(0.2, 1.55, f),
        THREE.MathUtils.lerp(-0.35, -0.2, f)
      );
    } else if (progress < 0.74) {
      const f = THREE.MathUtils.smoothstep(progress, 0.52, 0.74);
      desiredCamPos.set(
        THREE.MathUtils.lerp(-0.6, 3.2, f) + driftX * 0.6,
        THREE.MathUtils.lerp(3.25, 4.9, f) + driftY * 0.4,
        THREE.MathUtils.lerp(3.3, 6.9, f)
      );
      desiredLookAt.set(
        0.2,
        THREE.MathUtils.lerp(1.55, 0.55, f),
        THREE.MathUtils.lerp(-0.2, -0.6, f)
      );
    } else {
      const f = THREE.MathUtils.smoothstep(progress, 0.74, 1.0);
      desiredCamPos.set(
        THREE.MathUtils.lerp(3.2, 5.2, f) + driftX * 0.5,
        THREE.MathUtils.lerp(4.9, 3.9, f) + driftY * 0.4,
        THREE.MathUtils.lerp(6.9, 5.8, f)
      );
      desiredLookAt.set(0.3, 0.45, THREE.MathUtils.lerp(-0.6, -1.2, f));
    }

    const cam = state.camera;
    cam.position.x = THREE.MathUtils.damp(cam.position.x, desiredCamPos.x, 3.8, dt);
    cam.position.y = THREE.MathUtils.damp(cam.position.y, desiredCamPos.y, 3.8, dt);
    cam.position.z = THREE.MathUtils.damp(cam.position.z, desiredCamPos.z, 3.8, dt);

    currentLookAt.x = THREE.MathUtils.damp(currentLookAt.x, desiredLookAt.x, 4.2, dt);
    currentLookAt.y = THREE.MathUtils.damp(currentLookAt.y, desiredLookAt.y, 4.2, dt);
    currentLookAt.z = THREE.MathUtils.damp(currentLookAt.z, desiredLookAt.z, 4.2, dt);
    cam.lookAt(currentLookAt);

    if (quantumGroupRef.current) {
      const qScale = 0.42 + intelligenceWeight * 0.78;
      quantumGroupRef.current.scale.setScalar(
        THREE.MathUtils.damp(quantumGroupRef.current.scale.x, qScale, 5.0, dt)
      );
      quantumGroupRef.current.position.y = 1.45 + Math.sin(t * 0.9) * 0.08 + intelligenceWeight * 0.2;
      quantumGroupRef.current.rotation.y = t * 0.28;
    }
    if (outerRingRef.current) {
      outerRingRef.current.rotation.x = t * 0.35;
      outerRingRef.current.rotation.z = t * 0.16;
    }
    if (midRingRef.current) {
      midRingRef.current.rotation.y = -t * 0.46;
      midRingRef.current.rotation.x = Math.PI / 3 + Math.sin(t * 0.4) * 0.25;
    }
    if (innerCoreRef.current) {
      innerCoreRef.current.rotation.y = t * 0.65;
      innerCoreRef.current.rotation.z = -t * 0.32;
    }

    if (networkGroupRef.current) {
      networkGroupRef.current.children.forEach((child, idx) => {
        const node = NETWORK_NODES[idx];
        if (!node) return;
        const pulse = 0.5 + 0.5 * Math.sin(t * 2.8 - node.delay * 6.0);
        const targetScale = 0.78 + networkWeight * (0.45 + pulse * 0.35);
        child.scale.setScalar(THREE.MathUtils.damp(child.scale.x, targetScale, 6.0, dt));
      });
    }
  });

  return (
    <>
      <color attach="background" args={["#04121F"]} />
      <fog attach="fog" args={["#04121F", 9.5, 23]} />

      <ambientLight intensity={0.45} color="#7BC5D6" />
      <directionalLight position={[-6, 9, 4]} intensity={0.9} color="#2DE2E6" />
      <pointLight position={[2, 4, -2]} intensity={1.2} distance={14} color="#0FA3B1" />
      <pointLight position={[1.2, 1.5, 4.4]} intensity={0.75} distance={6} color="#FFB454" />

      {/* Stylized Andhra Pradesh Coastline & Topographic Mesh */}
      <mesh geometry={terrainGeometry} rotation={[-Math.PI / 2, 0, 0]}>
        <shaderMaterial ref={terrainMatRef} args={[shaderArgs.terrain]} />
      </mesh>

      {/* Rivers & Canals with Animated Flow + Caustic Shader */}
      <mesh geometry={riverMeshes.godavari}>
        <shaderMaterial ref={riverMainMatRef} args={[shaderArgs.riverMain]} />
      </mesh>
      <mesh geometry={riverMeshes.krishna}>
        <shaderMaterial ref={krishnaMatRef} args={[shaderArgs.riverMain]} />
      </mesh>
      <mesh geometry={riverMeshes.transfer}>
        <shaderMaterial ref={transferMatRef} args={[shaderArgs.riverMain]} />
      </mesh>
      <mesh geometry={riverMeshes.canal}>
        <shaderMaterial ref={canalMatRef} args={[shaderArgs.canal]} />
      </mesh>

      {/* Glowing Reservoir Basins (Godavari & Krishna) */}
      <mesh position={[-2.1, 0.34, -3.55]} rotation={[-Math.PI / 2, 0, 0]}>
        <planeGeometry args={[1.6, 1.6]} />
        <shaderMaterial ref={basinMatRef} args={[shaderArgs.basin]} />
      </mesh>
      <mesh position={[-2.65, 0.4, 1.45]} rotation={[-Math.PI / 2, 0, 0]}>
        <planeGeometry args={[1.5, 1.5]} />
        <shaderMaterial ref={basinMat2Ref} args={[shaderArgs.basin]} />
      </mesh>

      {/* Network Nodes (Reservoirs, Canal Hubs, Mandals, Villages) */}
      <group ref={networkGroupRef}>
        {NETWORK_NODES.map((node) => {
          const color =
            node.kind === "reservoir"
              ? "#2DE2E6"
              : node.kind === "tail"
                ? "#FFB454"
                : node.kind === "village" || node.kind === "mandal"
                  ? "#7BD389"
                  : "#0FA3B1";
          const radius = node.kind === "reservoir" ? 0.13 : 0.08;
          return (
            <group key={node.id} position={node.position}>
              <mesh position={[0, 0.16, 0]}>
                <sphereGeometry args={[radius, 14, 14]} />
                <meshBasicMaterial color={color} />
              </mesh>
              <mesh position={[0, 0.08, 0]}>
                <cylinderGeometry args={[0.012, 0.012, 0.16, 6]} />
                <meshBasicMaterial color={color} transparent opacity={0.55} />
              </mesh>
            </group>
          );
        })}
      </group>

      {/* Quantum-Circuit Inspired QAOA Sculpture */}
      <group ref={quantumGroupRef} position={[0.0, 1.45, -0.25]} scale={0.45}>
        <mesh ref={outerRingRef}>
          <torusGeometry args={[1.05, 0.016, 12, 72]} />
          <meshBasicMaterial color="#2DE2E6" transparent opacity={0.68} />
        </mesh>
        <mesh ref={midRingRef}>
          <torusGeometry args={[0.78, 0.014, 12, 64]} />
          <meshBasicMaterial color="#7BD389" transparent opacity={0.72} />
        </mesh>
        <mesh ref={innerCoreRef}>
          <icosahedronGeometry args={[0.42, 1]} />
          <meshBasicMaterial color="#2DE2E6" wireframe transparent opacity={0.62} />
        </mesh>
        <mesh>
          <sphereGeometry args={[0.14, 16, 16]} />
          <meshBasicMaterial color="#FFB454" />
        </mesh>
        {[0, 1, 2, 3].map((idx) => {
          const angle = (idx / 4) * Math.PI * 2;
          return (
            <mesh
              key={idx}
              position={[Math.cos(angle) * 1.05, Math.sin(angle) * 0.25, Math.sin(angle) * 1.05]}
            >
              <sphereGeometry args={[0.045, 10, 10]} />
              <meshBasicMaterial color={idx % 2 === 0 ? "#2DE2E6" : "#FFB454"} />
            </mesh>
          );
        })}
      </group>

      {/* Water Droplets / Qubits Floating Field */}
      <points geometry={particleGeo}>
        <shaderMaterial ref={particleMatRef} args={[shaderArgs.particles]} />
      </points>

      {/* Subtle Selective Bloom only on Desktop High Tier */}
      {isHigh ? (
        <EffectComposer multisampling={0}>
          <Bloom
            mipmapBlur
            intensity={0.44}
            luminanceThreshold={0.72}
            luminanceSmoothing={0.28}
          />
        </EffectComposer>
      ) : null}
    </>
  );
}
