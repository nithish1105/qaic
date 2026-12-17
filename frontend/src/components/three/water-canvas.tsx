"use client";

import * as React from "react";
import { Canvas } from "@react-three/fiber";
import type { RenderTier } from "@/lib/device-capabilities";
import type { ScrollSceneState } from "./scene-state";
import { WaterWorldScene } from "./water-world-scene";

interface WaterCanvasProps {
  tier: Exclude<RenderTier, "fallback">;
  sceneStateRef: React.MutableRefObject<ScrollSceneState>;
  onReady: () => void;
  paused?: boolean;
}

export default function WaterCanvas({ tier, sceneStateRef, onReady, paused = false }: WaterCanvasProps) {
  return (
    <Canvas
      frameloop={paused ? "never" : "always"}
      dpr={tier === "high" ? [1, 1.75] : [1, 1.2]}
      camera={{ position: [4.4, 4.8, 6.4], fov: 44, near: 0.1, far: 60 }}
      gl={{
        antialias: tier === "high",
        alpha: false,
        powerPreference: tier === "high" ? "high-performance" : "low-power",
      }}
      onCreated={() => {
        onReady();
      }}
      aria-hidden="true"
    >
      <WaterWorldScene tier={tier} sceneStateRef={sceneStateRef} />
    </Canvas>
  );
}
