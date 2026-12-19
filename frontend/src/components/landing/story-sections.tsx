"use client";

import * as React from "react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { motion } from "framer-motion";
import {
  ArrowRight,
  ArrowUpRight,
  CheckCircle2,
  Cpu,
  Droplets,
  GitBranch,
  Layers,
  ShieldCheck,
  Sprout,
  Waves,
} from "lucide-react";
import { AnimatedCounter } from "@/components/ui/animated-counter";
import { Button } from "@/components/ui/button";
import { GlassPanel } from "@/components/ui/glass-panel";
import { SectionHeading } from "@/components/ui/section-heading";
import { LanguageSwitcher } from "@/components/language-switcher";
import { LANDING_TELEMETRY } from "@/server/allocation-preview";
import { TiltCard } from "./tilt-card";
import { cn } from "@/lib/utils";

const NETWORK_KEYS = ["reservoirs", "canals", "mandals", "villages"] as const;
const PIPELINE_KEYS = ["data", "demand", "qubo", "qaoa", "allocation"] as const;
const CHALLENGE_KEYS = [
  "capacity",
  "equity",
  "reserves",
  "phenology",
  "interbasin",
  "feasibility",
] as const;
const HUMAN_KEYS = ["audit", "reserves", "appeals"] as const;

export function HeroSection() {
  const t = useTranslations("hero");

  return (
    <section
      id="hero"
      aria-labelledby="hero-heading"
      className="relative flex min-h-[100svh] items-end pb-16 pt-28 sm:items-center sm:pb-20 sm:pt-32"
    >
      {/* Left legibility gradient over WebGL river system */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-y-0 left-0 w-full max-w-4xl bg-gradient-to-r from-[#04121F]/90 via-[#04121F]/58 to-transparent"
      />

      <div className="relative z-10 mx-auto w-full max-w-[84rem] px-5 sm:px-8 lg:px-12">
        <div className="grid gap-12 lg:grid-cols-12 lg:items-end">
          <div className="lg:col-span-8">
            <motion.div
              initial={{ opacity: 0, y: 14 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.65, ease: [0.22, 1, 0.36, 1] }}
              className="mb-6 flex items-center gap-3"
            >
              <span className="inline-block h-2 w-2 rounded-full bg-[#2DE2E6] shadow-[0_0_12px_#2DE2E6]" />
              <span className="font-mono-tech text-[11px] uppercase tracking-[0.22em] text-[#2DE2E6]">
                {t("eyebrow")}
              </span>
            </motion.div>

            <motion.h1
              id="hero-heading"
              initial={{ opacity: 0, y: 22 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.85, delay: 0.08, ease: [0.22, 1, 0.36, 1] }}
              className="font-display text-[clamp(2.85rem,6.4vw,6.2rem)] font-normal leading-[0.98] tracking-[-0.03em] text-[#ECF6FA]"
            >
              <span className="block">{t("headlineLine1")}</span>{" "}
              <span className="mt-1 block italic text-[#2DE2E6]">
                {t("headlineAccent")}
              </span>
            </motion.h1>

            <motion.p
              initial={{ opacity: 0, y: 18 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.8, delay: 0.16, ease: [0.22, 1, 0.36, 1] }}
              className="mt-6 max-w-xl text-base leading-relaxed text-[#A5BED0] sm:text-xl"
            >
              {t("subline")}
            </motion.p>

            <motion.div
              initial={{ opacity: 0, y: 16 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.8, delay: 0.24, ease: [0.22, 1, 0.36, 1] }}
              className="mt-9 flex flex-wrap items-center gap-4"
            >
              <Button asChild variant="amber" size="lg">
                <a href="#problem">
                  <span>{t("ctaExplore")}</span>
                  <ArrowRight className="h-4 w-4" />
                </a>
              </Button>
              <Button asChild variant="aqua" size="lg">
                <Link href="/map">
                  <span>{t("ctaMap")}</span>
                  <ArrowUpRight className="h-4 w-4" />
                </Link>
              </Button>
              <Button asChild variant="outline" size="lg">
                <Link href="/admin" prefetch={false}>
                  <span>{t("ctaAdmin")}</span>
                  <ArrowUpRight className="h-4 w-4" />
                </Link>
              </Button>
            </motion.div>
          </div>

          {/* Right bottom micro-coordinate caption */}
          <div className="lg:col-span-4 lg:flex lg:justify-end">
            <div className="inline-flex flex-col gap-2 border-l border-[#8FD6E8]/25 pl-4 text-left">
              <span className="font-mono-tech text-[10px] tracking-[0.2em] text-[#7696AF]">
                {LANDING_TELEMETRY.coordinates}
              </span>
              <span className="font-mono-tech text-[11px] tracking-[0.14em] text-[#9BB4C7]">
                {t("telemetryLabel")}
              </span>
            </div>
          </div>
        </div>

        {/* Scroll cue */}
        <div className="mt-14 flex items-center gap-4 border-t border-[#8FD6E8]/12 pt-5 sm:mt-20">
          <span className="h-5 w-px bg-gradient-to-b from-[#2DE2E6] to-transparent" />
          <a
            href="#problem"
            className="font-mono-tech text-[11px] uppercase tracking-[0.2em] text-[#9BB4C7] transition-colors hover:text-[#2DE2E6]"
          >
            {t("scrollHint")}
          </a>
        </div>
      </div>
    </section>
  );
}

export function ProblemSection() {
  const t = useTranslations("story.problem");

  return (
    <section
      id="problem"
      aria-labelledby="problem-heading"
      className="relative py-24 lg:min-h-[120vh] lg:py-32"
    >
      <div className="mx-auto max-w-[84rem] px-5 sm:px-8 lg:sticky lg:top-28 lg:px-12">
        <div className="grid gap-10 lg:grid-cols-12 lg:items-center">
          <div className="lg:col-span-6">
            <GlassPanel tone="default" ticks className="p-6 sm:p-9">
              <SectionHeading
                index={t("index")}
                title={t("title")}
                accent={t("titleAccent")}
                accentTone="amber"
                description={t("body")}
              />

              {/* Canal thinning visual profile */}
              <div className="mt-8 border-t border-[#8FD6E8]/12 pt-6">
                <div className="mb-3 flex items-center justify-between gap-4 font-mono-tech text-xs">
                  <span className="text-[#7BD389]">
                    {t("metricHeadLabel")}: <strong>{t("metricHeadValue")}</strong>
                  </span>
                  <span className="text-[#FFB454]">
                    {t("metricTailLabel")}: <strong>{t("metricTailValue")}</strong>
                  </span>
                </div>

                <svg
                  viewBox="0 0 540 90"
                  className="h-20 w-full"
                  role="img"
                  aria-label={t("caption")}
                >
                  <defs>
                    <linearGradient id="canal-thinning" x1="0%" y1="0%" x2="100%" y2="0%">
                      <stop offset="0%" stopColor="#2DE2E6" stopOpacity="0.95" />
                      <stop offset="48%" stopColor="#0FA3B1" stopOpacity="0.72" />
                      <stop offset="100%" stopColor="#FFB454" stopOpacity="0.55" />
                    </linearGradient>
                  </defs>
                  {/* Canal banks */}
                  <line x1="8" y1="18" x2="532" y2="34" stroke="rgba(143,214,232,0.22)" strokeWidth="1" />
                  <line x1="8" y1="68" x2="532" y2="48" stroke="rgba(143,214,232,0.22)" strokeWidth="1" />
                  {/* Thinning water volume polygon */}
                  <polygon
                    points="10,22 250,31 530,38 530,44 250,56 10,64"
                    fill="url(#canal-thinning)"
                  />
                  {/* Reach markers */}
                  <circle cx="32" cy="43" r="4.5" fill="#2DE2E6" />
                  <circle cx="270" cy="43" r="4" fill="#7BD389" />
                  <circle cx="516" cy="41" r="4.5" fill="#FFB454" />
                </svg>

                <p className="mt-2 font-mono-tech text-[11px] text-[#7696AF]">
                  {t("caption")}
                </p>
              </div>
            </GlassPanel>
          </div>

          <div className="hidden lg:col-span-6 lg:block" aria-hidden="true" />
        </div>
      </div>
    </section>
  );
}

export function NetworkSection() {
  const t = useTranslations("story.network");
  const [activeNode, setActiveNode] = React.useState<(typeof NETWORK_KEYS)[number]>("reservoirs");

  return (
    <section
      id="network"
      aria-labelledby="network-heading"
      className="relative py-24 lg:min-h-[115vh] lg:py-32"
    >
      <div className="mx-auto max-w-[84rem] px-5 sm:px-8 lg:sticky lg:top-28 lg:px-12">
        <div className="grid gap-10 lg:grid-cols-12 lg:items-center">
          <div className="hidden lg:col-span-5 lg:block" aria-hidden="true" />

          <div className="lg:col-span-7">
            <GlassPanel tone="aqua" ticks className="p-6 sm:p-9">
              <SectionHeading
                index={t("index")}
                title={t("title")}
                accent={t("titleAccent")}
                accentTone="aqua"
                description={t("body")}
              />

              {/* Connected directed chain selector */}
              <div className="mt-8 grid grid-cols-2 gap-2.5 sm:grid-cols-4">
                {NETWORK_KEYS.map((key, idx) => {
                  const selected = activeNode === key;
                  return (
                    <button
                      key={key}
                      type="button"
                      data-cursor="magnetic"
                      aria-pressed={selected}
                      onClick={() => setActiveNode(key)}
                      className={cn(
                        "group relative flex flex-col items-start rounded-md border px-3.5 py-3 text-left transition-all duration-200",
                        selected
                          ? "border-[#2DE2E6] bg-[#2DE2E6]/14 text-[#ECF6FA] shadow-[0_0_24px_rgba(45,226,230,0.16)]"
                          : "border-[#8FD6E8]/15 bg-[#04121F]/60 text-[#9BB4C7] hover:border-[#2DE2E6]/45 hover:text-[#ECF6FA]"
                      )}
                    >
                      <span className="font-mono-tech text-[10px] tracking-widest text-[#2DE2E6]">
                        0{idx + 1}
                      </span>
                      <span className="mt-1 text-xs font-semibold sm:text-sm">
                        {t(`nodes.${key}.label`)}
                      </span>
                    </button>
                  );
                })}
              </div>

              <div className="mt-5 flex items-start gap-3 rounded-md border border-[#8FD6E8]/15 bg-[#04121F]/70 p-4">
                <GitBranch className="mt-0.5 h-4 w-4 shrink-0 text-[#2DE2E6]" />
                <div>
                  <div className="font-mono-tech text-[11px] uppercase tracking-[0.16em] text-[#2DE2E6]">
                    {t(`nodes.${activeNode}.label`)}
                  </div>
                  <p className="mt-1 text-sm leading-relaxed text-[#A5BED0]">
                    {t(`nodes.${activeNode}.detail`)}
                  </p>
                </div>
              </div>
            </GlassPanel>
          </div>
        </div>
      </div>
    </section>
  );
}

export function IntelligenceSection() {
  const t = useTranslations("story.intelligence");
  const [activeIndex, setActiveIndex] = React.useState(2);

  React.useEffect(() => {
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduced) return;
    const timer = window.setInterval(() => {
      setActiveIndex((prev) => (prev + 1) % PIPELINE_KEYS.length);
    }, 3200);
    return () => window.clearInterval(timer);
  }, []);

  const activeKey = PIPELINE_KEYS[activeIndex];
  const stageMeta = LANDING_TELEMETRY.pipelineStages[activeIndex];

  return (
    <section
      id="intelligence"
      aria-labelledby="intelligence-heading"
      className="relative py-24 lg:min-h-[120vh] lg:py-32"
    >
      <div className="mx-auto max-w-[84rem] px-5 sm:px-8 lg:sticky lg:top-24 lg:px-12">
        <div className="grid gap-10 lg:grid-cols-12 lg:items-center">
          <div className="lg:col-span-7">
            <GlassPanel tone="teal" ticks className="p-6 sm:p-9">
              <SectionHeading
                index={t("index")}
                title={t("title")}
                accent={t("titleAccent")}
                accentTone="paddy"
                description={t("body")}
              />

              {/* Animated 5-stage pipeline */}
              <div
                role="tablist"
                aria-label={`${t("title")} ${t("titleAccent")}`}
                className="mt-8 grid gap-2 sm:grid-cols-5"
              >
                {PIPELINE_KEYS.map((key, idx) => {
                  const isActive = idx === activeIndex;
                  return (
                    <button
                      key={key}
                      type="button"
                      role="tab"
                      aria-selected={isActive}
                      data-cursor="magnetic"
                      onClick={() => setActiveIndex(idx)}
                      className={cn(
                        "relative flex flex-col justify-between rounded-md border p-3 text-left transition-all duration-300",
                        isActive
                          ? "border-[#7BD389] bg-[#7BD389]/14 text-[#ECF6FA]"
                          : "border-[#8FD6E8]/15 bg-[#04121F]/55 text-[#9BB4C7] hover:border-[#2DE2E6]/40"
                      )}
                    >
                      <span className="font-mono-tech text-[10px] tracking-widest text-[#7BD389]">
                        {LANDING_TELEMETRY.pipelineStages[idx].code}
                      </span>
                      <span className="mt-2 text-xs font-semibold leading-snug">
                        {t(`stages.${key}.label`)}
                      </span>
                      {isActive ? (
                        <motion.span
                          layoutId="pipeline-active-bar"
                          className="mt-2.5 block h-0.5 w-full bg-[#7BD389]"
                        />
                      ) : (
                        <span className="mt-2.5 block h-0.5 w-full bg-white/10" />
                      )}
                    </button>
                  );
                })}
              </div>

              {/* Active Stage Detail */}
              <div className="mt-5 rounded-md border border-[#8FD6E8]/18 bg-[#04121F]/78 p-5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-mono-tech text-[11px] uppercase tracking-[0.18em] text-[#7BD389]">
                    {t(`stages.${activeKey}.tag`)}
                  </span>
                  <span className="font-mono-tech rounded border border-[#2DE2E6]/30 bg-[#2DE2E6]/10 px-2.5 py-0.5 text-[11px] text-[#2DE2E6]">
                    {stageMeta.metric}
                  </span>
                </div>
                <h3 className="mt-2.5 font-display text-xl text-[#ECF6FA]">
                  {t(`stages.${activeKey}.title`)}
                </h3>
                <p className="mt-1.5 text-sm leading-relaxed text-[#A5BED0]">
                  {t(`stages.${activeKey}.detail`)}
                </p>
              </div>
            </GlassPanel>
          </div>

          {/* Open space on right where QAOA quantum-circuit 3D sculpture orbits */}
          <div className="hidden lg:col-span-5 lg:block" aria-hidden="true" />
        </div>
      </div>
    </section>
  );
}

const CHALLENGE_ICONS = [
  Waves,
  Droplets,
  ShieldCheck,
  Sprout,
  GitBranch,
  Cpu,
];

export function ChallengesSection() {
  const t = useTranslations("story.challenges");

  return (
    <section
      id="challenges"
      aria-labelledby="challenges-heading"
      className="relative py-24 sm:py-32"
    >
      <div className="mx-auto max-w-[84rem] px-5 sm:px-8 lg:px-12">
        <SectionHeading
          index={t("index")}
          title={t("title")}
          accent={t("titleAccent")}
          accentTone="aqua"
          description={t("body")}
          layout="split"
        />

        <div className="mt-14 grid grid-cols-1 gap-5 md:grid-cols-2 xl:grid-cols-3">
          {CHALLENGE_KEYS.map((key, idx) => {
            const Icon = CHALLENGE_ICONS[idx];
            return (
              <TiltCard
                key={key}
                maxTilt={7}
                className={cn(
                  "rounded-lg",
                  idx % 3 === 1 ? "xl:translate-y-4" : "",
                  idx % 3 === 2 ? "xl:translate-y-8" : ""
                )}
              >
                <GlassPanel
                  tone={idx === 1 || idx === 5 ? "amber" : "default"}
                  ticks
                  className="flex h-full flex-col justify-between p-6 sm:p-7"
                >
                  <div>
                    <div className="flex items-center justify-between gap-3 border-b border-[#8FD6E8]/12 pb-4">
                      <span className="font-mono-tech text-xs tracking-[0.18em] text-[#2DE2E6]">
                        {t(`items.${key}.code`)}
                      </span>
                      <Icon className="h-4 w-4 text-[#9BB4C7]" aria-hidden="true" />
                    </div>

                    <h3 className="mt-5 font-display text-xl font-normal text-[#ECF6FA] sm:text-2xl">
                      {t(`items.${key}.title`)}
                    </h3>

                    <p className="mt-3 text-sm leading-relaxed text-[#A5BED0]">
                      {t(`items.${key}.description`)}
                    </p>
                  </div>

                  <div className="mt-6 flex items-center justify-between border-t border-[#8FD6E8]/10 pt-4">
                    <span className="font-mono-tech text-[11px] uppercase tracking-[0.14em] text-[#FFB454]">
                      {t(`items.${key}.metric`)}
                    </span>
                    <span className="h-1.5 w-1.5 rounded-full bg-[#2DE2E6]/70" />
                  </div>
                </GlassPanel>
              </TiltCard>
            );
          })}
        </div>
      </div>
    </section>
  );
}

export function HumanControlSection() {
  const t = useTranslations("story.human");

  return (
    <section
      id="human"
      aria-labelledby="human-heading"
      className="relative py-28 sm:py-36"
    >
      <div className="mx-auto max-w-[84rem] px-5 sm:px-8 lg:px-12">
        <div className="q-hairline-t q-hairline-b bg-[#04121F]/65 py-16 backdrop-blur-sm sm:py-20">
          <div className="grid gap-12 lg:grid-cols-12 lg:items-start">
            <div className="lg:col-span-6">
              <SectionHeading
                index={t("index")}
                title={t("title")}
                accent={t("titleAccent")}
                accentTone="paddy"
                description={t("body")}
              />
            </div>

            <div className="space-y-4 lg:col-span-6">
              {HUMAN_KEYS.map((key, idx) => (
                <div
                  key={key}
                  className="flex items-start gap-4 border-b border-[#8FD6E8]/14 pb-5 last:border-b-0 last:pb-0"
                >
                  <span className="font-mono-tech mt-0.5 text-xs text-[#7BD389]">
                    0{idx + 1}
                  </span>
                  <div>
                    <h3 className="flex items-center gap-2 text-base font-medium text-[#ECF6FA]">
                      <CheckCircle2 className="h-4 w-4 text-[#7BD389]" aria-hidden="true" />
                      <span>{t(`principles.${key}.label`)}</span>
                    </h3>
                    <p className="mt-1 text-sm leading-relaxed text-[#A5BED0]">
                      {t(`principles.${key}.detail`)}
                    </p>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

export function StatsStripSection() {
  const t = useTranslations("stats");

  return (
    <section
      id="stats"
      aria-labelledby="stats-heading"
      className="relative py-16 sm:py-20"
    >
      <div className="mx-auto max-w-[84rem] px-5 sm:px-8 lg:px-12">
        <GlassPanel tone="aqua" className="p-6 sm:p-10">
          <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[#8FD6E8]/15 pb-6">
            <div>
              <span className="inline-flex items-center gap-2 rounded-full border border-[#FFB454]/45 bg-[#FFB454]/12 px-3 py-1 font-mono-tech text-[11px] font-medium uppercase tracking-[0.16em] text-[#FFB454]">
                <span className="h-1.5 w-1.5 rounded-full bg-[#FFB454]" />
                {t("badge")}
              </span>
              <h2
                id="stats-heading"
                className="mt-3 font-display text-2xl text-[#ECF6FA] sm:text-3xl"
              >
                {t("title")}
              </h2>
            </div>
            <p className="max-w-md text-xs leading-relaxed text-[#9BB4C7] sm:text-sm">
              {t("note")}
            </p>
          </div>

          <div className="mt-8 grid grid-cols-1 gap-8 sm:grid-cols-2 lg:grid-cols-4">
            {LANDING_TELEMETRY.metrics.map((metric) => {
              const unit = t(`items.${metric.id}.unit`);
              return (
                <div
                  key={metric.id}
                  className="border-l border-[#2DE2E6]/28 pl-4"
                >
                  <div className="flex items-baseline gap-2">
                    <AnimatedCounter
                      value={metric.value}
                      decimals={metric.decimals}
                      className="text-3xl font-semibold tracking-tight text-[#ECF6FA] sm:text-4xl"
                    />
                    {unit ? (
                      <span className="font-mono-tech text-xs font-medium text-[#2DE2E6]">
                        {unit}
                      </span>
                    ) : null}
                  </div>
                  <div className="mt-2 text-sm font-medium text-[#ECF6FA]">
                    {t(`items.${metric.id}.label`)}
                  </div>
                  <div className="mt-1 text-xs text-[#7696AF]">
                    {t(`items.${metric.id}.sub`)}
                  </div>
                </div>
              );
            })}
          </div>
        </GlassPanel>
      </div>
    </section>
  );
}

export function PortalsSection() {
  const t = useTranslations("portals");

  const portals = [
    {
      key: "admin" as const,
      href: "/admin",
      tone: "aqua" as const,
      buttonVariant: "aqua" as const,
      glow: "rgba(45, 226, 230, 0.2)",
      icon: Layers,
    },
    {
      key: "farmer" as const,
      href: "/farmer",
      tone: "paddy" as const,
      buttonVariant: "amber" as const,
      glow: "rgba(123, 211, 137, 0.2)",
      icon: Sprout,
    },
  ];

  return (
    <section
      id="portals"
      aria-labelledby="portals-heading"
      className="relative py-24 sm:py-32"
    >
      <div className="mx-auto max-w-[84rem] px-5 sm:px-8 lg:px-12">
        <SectionHeading
          index={t("index")}
          title={t("title")}
          accent={t("titleAccent")}
          accentTone="amber"
          description={t("body")}
          layout="split"
        />

        <div className="mt-14 grid grid-cols-1 gap-7 lg:grid-cols-2">
          {portals.map((portal) => {
            const Icon = portal.icon;
            const highlights = t.raw(`${portal.key}.highlights`) as string[];
            return (
              <TiltCard
                key={portal.key}
                maxTilt={5}
                glowColor={portal.glow}
                className="rounded-xl"
              >
                <GlassPanel
                  tone={portal.tone}
                  ticks
                  className="group relative flex min-h-[420px] flex-col justify-between overflow-hidden rounded-xl p-8 sm:p-10"
                >
                  {/* Architectural portal frame detail */}
                  <div
                    aria-hidden="true"
                    className="pointer-events-none absolute right-6 top-6 bottom-6 w-px bg-gradient-to-b from-transparent via-[#8FD6E8]/25 to-transparent"
                  />

                  <div>
                    <div className="flex items-center justify-between gap-3">
                      <span className="font-mono-tech text-[11px] uppercase tracking-[0.2em] text-[#2DE2E6]">
                        {t(`${portal.key}.tag`)}
                      </span>
                      <Icon className="h-5 w-5 text-[#9BB4C7]" aria-hidden="true" />
                    </div>

                    <h3 className="mt-6 font-display text-3xl font-normal text-[#ECF6FA] sm:text-4xl">
                      {t(`${portal.key}.title`)}
                    </h3>

                    <p className="mt-4 max-w-md text-sm leading-relaxed text-[#A5BED0] sm:text-base">
                      {t(`${portal.key}.description`)}
                    </p>

                    <ul className="mt-7 space-y-2.5 border-t border-[#8FD6E8]/12 pt-5">
                      {highlights.map((item) => (
                        <li
                          key={item}
                          className="flex items-center gap-2.5 text-xs text-[#9BB4C7] sm:text-sm"
                        >
                          <span className="h-1 w-1 rounded-full bg-[#2DE2E6]" />
                          <span>{item}</span>
                        </li>
                      ))}
                    </ul>
                  </div>

                  <div className="mt-9">
                    <Button asChild variant={portal.buttonVariant} size="lg">
                      <Link href={portal.href} prefetch={false}>
                        <span>{t(`${portal.key}.cta`)}</span>
                        <ArrowUpRight className="h-4 w-4" />
                      </Link>
                    </Button>
                  </div>
                </GlassPanel>
              </TiltCard>
            );
          })}
        </div>
      </div>
    </section>
  );
}

export function HonestNotesSection() {
  const t = useTranslations("honestNotes");
  const points = t.raw("points") as string[];

  return (
    <section
      id="honest-notes"
      aria-labelledby="honest-notes-heading"
      className="relative py-20 sm:py-24"
    >
      <div className="mx-auto max-w-[84rem] px-5 sm:px-8 lg:px-12">
        <div className="rounded-lg border border-[#8FD6E8]/18 bg-[#04121F]/80 p-7 backdrop-blur-md sm:p-11">
          <div className="font-mono-tech text-[11px] uppercase tracking-[0.22em] text-[#FFB454]">
            {t("eyebrow")}
          </div>

          <blockquote
            id="honest-notes-heading"
            className="mt-4 max-w-4xl font-display text-2xl font-normal leading-snug text-[#ECF6FA] sm:text-3xl"
          >
            {t("statement")}
          </blockquote>

          <div className="mt-8 grid gap-5 border-t border-[#8FD6E8]/14 pt-6 md:grid-cols-3">
            {points.map((point, idx) => (
              <div key={idx} className="flex items-start gap-3">
                <span className="font-mono-tech text-xs text-[#7696AF]">
                  0{idx + 1}
                </span>
                <p className="text-xs leading-relaxed text-[#9BB4C7] sm:text-sm">
                  {point}
                </p>
              </div>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}

export function SiteFooter() {
  const t = useTranslations("footer");
  const navT = useTranslations("nav");
  const portalsT = useTranslations("portals");

  return (
    <footer className="relative z-10 border-t border-[#8FD6E8]/15 bg-[#04121F]/90 backdrop-blur-lg">
      <div className="mx-auto max-w-[84rem] px-5 py-14 sm:px-8 lg:px-12">
        <div className="grid gap-10 lg:grid-cols-12">
          <div className="lg:col-span-5">
            <div className="flex items-center gap-3">
              <span className="grid h-8 w-8 place-items-center rounded-md border border-[#2DE2E6]/40 bg-[#071A2C] font-display text-base font-semibold text-[#2DE2E6]">
                Q
              </span>
              <span className="font-mono-tech text-xs font-semibold tracking-[0.2em] text-[#ECF6FA]">
                {navT("brand")}
              </span>
            </div>
            <p className="mt-4 max-w-sm text-sm leading-relaxed text-[#9BB4C7]">
              {t("tagline")}
            </p>
          </div>

          <div className="grid grid-cols-2 gap-8 sm:grid-cols-3 lg:col-span-7">
            <div>
              <div className="font-mono-tech text-[10px] uppercase tracking-[0.2em] text-[#7696AF]">
                {t("navTitle")}
              </div>
              <ul className="mt-4 space-y-2.5 text-sm text-[#A5BED0]">
                <li>
                  <a href="#problem" className="hover:text-[#2DE2E6]">
                    {navT("story")}
                  </a>
                </li>
                <li>
                  <a href="#intelligence" className="hover:text-[#2DE2E6]">
                    {navT("pipeline")}
                  </a>
                </li>
                <li>
                  <a href="#challenges" className="hover:text-[#2DE2E6]">
                    {navT("challenges")}
                  </a>
                </li>
                <li>
                  <Link href="/map" className="hover:text-[#2DE2E6]">
                    {navT("map")}
                  </Link>
                </li>
              </ul>
            </div>

            <div>
              <div className="font-mono-tech text-[10px] uppercase tracking-[0.2em] text-[#7696AF]">
                {t("portalsTitle")}
              </div>
              <ul className="mt-4 space-y-2.5 text-sm text-[#A5BED0]">
                <li>
                  <Link href="/admin" prefetch={false} className="hover:text-[#2DE2E6]">
                    {portalsT("admin.title")}
                  </Link>
                </li>
                <li>
                  <Link href="/farmer" prefetch={false} className="hover:text-[#2DE2E6]">
                    {portalsT("farmer.title")}
                  </Link>
                </li>
                <li>
                  <Link href="/dashboard" className="hover:text-[#2DE2E6]">
                    {t("workspaceLink")}
                  </Link>
                </li>
              </ul>
            </div>

            <div className="col-span-2 sm:col-span-1">
              <div className="font-mono-tech text-[10px] uppercase tracking-[0.2em] text-[#7696AF]">
                {t("languageTitle")}
              </div>
              <div className="mt-4">
                <LanguageSwitcher />
              </div>
            </div>
          </div>
        </div>

        <div className="mt-12 flex flex-col justify-between gap-3 border-t border-[#8FD6E8]/12 pt-6 text-xs text-[#7696AF] sm:flex-row sm:items-center">
          <span>{t("copyright")}</span>
          <span>{t("disclaimer")}</span>
        </div>
      </div>
    </footer>
  );
}
