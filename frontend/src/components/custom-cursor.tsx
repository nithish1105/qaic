"use client";

import * as React from "react";

interface Ripple {
  x: number;
  y: number;
  radius: number;
  maxRadius: number;
  alpha: number;
  amber: boolean;
}

export function CustomCursor() {
  const canvasRef = React.useRef<HTMLCanvasElement | null>(null);
  const ringRef = React.useRef<HTMLDivElement | null>(null);
  const dotRef = React.useRef<HTMLDivElement | null>(null);
  const [enabled, setEnabled] = React.useState(false);

  React.useEffect(() => {
    if (typeof window === "undefined") return;
    const finePointer = window.matchMedia("(pointer: fine)").matches;
    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (!finePointer || reducedMotion) return;
    setEnabled(true);
  }, []);

  React.useEffect(() => {
    if (!enabled) return;

    const canvas = canvasRef.current;
    const ring = ringRef.current;
    const dot = dotRef.current;
    if (!canvas || !ring || !dot) return;

    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    let dpr = Math.min(window.devicePixelRatio || 1, 2);
    const resize = () => {
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.floor(window.innerWidth * dpr);
      canvas.height = Math.floor(window.innerHeight * dpr);
      canvas.style.width = `${window.innerWidth}px`;
      canvas.style.height = `${window.innerHeight}px`;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    resize();

    const target = { x: window.innerWidth * 0.5, y: window.innerHeight * 0.5 };
    const ringPos = { ...target };
    const dotPos = { ...target };
    const lastRipplePos = { ...target };
    let visible = false;
    let magneticHover = false;
    let lastRippleTime = 0;
    const ripples: Ripple[] = [];

    const spawnRipple = (x: number, y: number, maxRadius: number, amber = false) => {
      ripples.push({ x, y, radius: 3, maxRadius, alpha: amber ? 0.5 : 0.28, amber });
      if (ripples.length > 26) ripples.shift();
    };

    const onPointerMove = (e: PointerEvent) => {
      target.x = e.clientX;
      target.y = e.clientY;
      if (!visible) {
        visible = true;
        ringPos.x = target.x;
        ringPos.y = target.y;
        dotPos.x = target.x;
        dotPos.y = target.y;
        ring.style.opacity = "1";
        dot.style.opacity = "1";
      }

      const el = e.target as HTMLElement | null;
      const isMagnetic = Boolean(el?.closest("a, button, [data-cursor='magnetic']"));
      if (isMagnetic !== magneticHover) {
        magneticHover = isMagnetic;
        ring.dataset.active = isMagnetic ? "true" : "false";
      }

      const now = performance.now();
      const dist = Math.hypot(target.x - lastRipplePos.x, target.y - lastRipplePos.y);
      if (dist > 26 && now - lastRippleTime > 38) {
        lastRipplePos.x = target.x;
        lastRipplePos.y = target.y;
        lastRippleTime = now;
        spawnRipple(target.x, target.y, 26, false);
      }
    };

    const onPointerDown = (e: PointerEvent) => {
      spawnRipple(e.clientX, e.clientY, 52, true);
    };

    const onPointerLeave = () => {
      visible = false;
      ring.style.opacity = "0";
      dot.style.opacity = "0";
    };

    window.addEventListener("resize", resize);
    window.addEventListener("pointermove", onPointerMove, { passive: true });
    window.addEventListener("pointerdown", onPointerDown, { passive: true });
    document.addEventListener("mouseleave", onPointerLeave);

    let rafId = 0;
    const render = () => {
      ringPos.x += (target.x - ringPos.x) * 0.2;
      ringPos.y += (target.y - ringPos.y) * 0.2;
      dotPos.x += (target.x - dotPos.x) * 0.55;
      dotPos.y += (target.y - dotPos.y) * 0.55;

      const scale = magneticHover ? 1.55 : 1;
      ring.style.transform = `translate3d(${ringPos.x}px, ${ringPos.y}px, 0) translate(-50%, -50%) scale(${scale})`;
      dot.style.transform = `translate3d(${dotPos.x}px, ${dotPos.y}px, 0) translate(-50%, -50%)`;

      ctx.clearRect(0, 0, window.innerWidth, window.innerHeight);
      for (let i = ripples.length - 1; i >= 0; i -= 1) {
        const r = ripples[i];
        r.radius += (r.maxRadius - r.radius) * 0.085 + 0.35;
        r.alpha *= 0.945;

        ctx.beginPath();
        ctx.arc(r.x, r.y, r.radius, 0, Math.PI * 2);
        ctx.strokeStyle = r.amber
          ? `rgba(255, 180, 84, ${r.alpha.toFixed(3)})`
          : `rgba(45, 226, 230, ${r.alpha.toFixed(3)})`;
        ctx.lineWidth = r.amber ? 1.25 : 0.9;
        ctx.stroke();

        if (r.alpha < 0.015 || r.radius >= r.maxRadius) {
          ripples.splice(i, 1);
        }
      }

      rafId = requestAnimationFrame(render);
    };

    rafId = requestAnimationFrame(render);

    return () => {
      cancelAnimationFrame(rafId);
      window.removeEventListener("resize", resize);
      window.removeEventListener("pointermove", onPointerMove);
      window.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("mouseleave", onPointerLeave);
    };
  }, [enabled]);

  if (!enabled) return null;

  return (
    <div aria-hidden="true" className="pointer-events-none fixed inset-0 z-[80]">
      <canvas ref={canvasRef} className="pointer-events-none fixed inset-0" />
      <div
        ref={ringRef}
        data-active="false"
        className="fixed top-0 left-0 h-8 w-8 rounded-full border border-[#2DE2E6]/55 opacity-0 transition-[border-color,background-color] duration-200 data-[active=true]:border-[#FFB454]/80 data-[active=true]:bg-[#FFB454]/10"
      />
      <div
        ref={dotRef}
        className="fixed top-0 left-0 h-1.5 w-1.5 rounded-full bg-[#2DE2E6] opacity-0 shadow-[0_0_10px_rgba(45,226,230,0.8)]"
      />
    </div>
  );
}
