import type { Config } from "tailwindcss";
import { designTokens } from "./src/lib/design-tokens";

const config: Config = {
  content: [
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/lib/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        ocean: {
          deep: designTokens.colors.ocean.deep,
          mid: designTokens.colors.ocean.mid,
          elevated: designTokens.colors.ocean.elevated,
          surface: designTokens.colors.ocean.surface,
          abyss: designTokens.colors.ocean.abyss,
        },
        aqua: {
          glow: designTokens.colors.aqua.glow,
          soft: designTokens.colors.aqua.soft,
          dim: designTokens.colors.aqua.dim,
        },
        godavari: {
          DEFAULT: designTokens.colors.teal.godavari,
          bright: designTokens.colors.teal.bright,
          deep: designTokens.colors.teal.deep,
        },
        paddy: {
          DEFAULT: designTokens.colors.paddy.green,
          soft: designTokens.colors.paddy.soft,
          deep: designTokens.colors.paddy.deep,
        },
        sunrise: {
          DEFAULT: designTokens.colors.sunrise.amber,
          warm: designTokens.colors.sunrise.warm,
          muted: designTokens.colors.sunrise.muted,
        },
        ink: {
          primary: designTokens.colors.ink.primary,
          secondary: designTokens.colors.ink.secondary,
          muted: designTokens.colors.ink.muted,
          subtle: designTokens.colors.ink.subtle,
        },
      },
      fontFamily: {
        display: designTokens.typography.fonts.display,
        sans: designTokens.typography.fonts.sans,
        mono: designTokens.typography.fonts.mono,
      },
      spacing: {
        gutter: "clamp(1.25rem, 4vw, 3.5rem)",
        section: "clamp(5.5rem, 11vw, 9.5rem)",
        "18": "4.5rem",
        "22": "5.5rem",
      },
      maxWidth: {
        canvas: designTokens.spacing.containerMax,
      },
      borderRadius: {
        xs: designTokens.radii.xs,
        sm: designTokens.radii.sm,
        md: designTokens.radii.md,
        lg: designTokens.radii.lg,
        xl: designTokens.radii.xl,
      },
      boxShadow: {
        "aqua-glow": designTokens.shadows.aquaGlow,
        "amber-glow": designTokens.shadows.amberGlow,
        "glass-panel": designTokens.shadows.glassPanel,
      },
    },
  },
  plugins: [],
};

export default config;
