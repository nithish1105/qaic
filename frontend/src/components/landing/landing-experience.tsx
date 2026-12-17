"use client";

import * as React from "react";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import Lenis from "lenis";
import { CustomCursor } from "@/components/custom-cursor";
import { LoadingScreen } from "@/components/loading-screen";
import { SceneBackdrop } from "@/components/three/scene-backdrop";
import { createInitialSceneState } from "@/components/three/scene-state";
import { SiteHeader } from "./site-header";
import {
  ChallengesSection,
  HeroSection,
  HonestNotesSection,
  HumanControlSection,
  IntelligenceSection,
  NetworkSection,
  PortalsSection,
  ProblemSection,
  SiteFooter,
  StatsStripSection,
} from "./story-sections";

gsap.registerPlugin(ScrollTrigger);

export function LandingExperience() {
  const storyContainerRef = React.useRef<HTMLDivElement | null>(null);
  const sceneStateRef = React.useRef(createInitialSceneState());
  const [sceneReady, setSceneReady] = React.useState(false);

  const handleSceneReady = React.useCallback(() => {
    setSceneReady(true);
  }, []);

  // Wire Lenis smooth scroll + GSAP ScrollTrigger camera choreography
  React.useEffect(() => {
    if (typeof window === "undefined") return;
    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    let lenis: Lenis | null = null;
    let tickerCallback: ((time: number) => void) | null = null;

    if (!reducedMotion) {
      lenis = new Lenis({
        duration: 1.15,
        easing: (t) => Math.min(1, 1.001 - Math.pow(2, -10 * t)),
        smoothWheel: true,
      });

      lenis.on("scroll", ScrollTrigger.update);

      tickerCallback = (time: number) => {
        lenis?.raf(time * 1000);
      };
      gsap.ticker.add(tickerCallback);
      gsap.ticker.lagSmoothing(0);
    }

    const ctx = gsap.context(() => {
      if (!storyContainerRef.current) return;
      ScrollTrigger.create({
        trigger: storyContainerRef.current,
        start: "top top",
        end: "bottom bottom",
        scrub: true,
        onUpdate: (self) => {
          sceneStateRef.current.progress = self.progress;
        },
      });
    }, storyContainerRef);

    return () => {
      ctx.revert();
      if (tickerCallback) gsap.ticker.remove(tickerCallback);
      lenis?.destroy();
    };
  }, []);

  return (
    <div ref={storyContainerRef} className="relative min-h-screen bg-[#04121F] text-[#ECF6FA]">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-4 focus:left-4 focus:z-[120] focus:rounded-md focus:bg-[#FFB454] focus:px-4 focus:py-2 focus:text-sm focus:font-semibold focus:text-[#04121F]"
      >
        Skip to content
      </a>

      <LoadingScreen ready={sceneReady} />
      <CustomCursor />
      <SceneBackdrop sceneStateRef={sceneStateRef} onReady={handleSceneReady} />

      <SiteHeader />

      <main id="main-content" className="relative z-10">
        <HeroSection />
        <ProblemSection />
        <NetworkSection />
        <IntelligenceSection />
        <ChallengesSection />
        <HumanControlSection />
        <StatsStripSection />
        <PortalsSection />
        <HonestNotesSection />
      </main>

      <SiteFooter />
    </div>
  );
}
