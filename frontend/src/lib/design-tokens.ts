/**
 * Q-WATER AP Design System Tokens
 * Theme: "Living water meets quantum precision"
 */

export const colors = {
  ocean: {
    deep: "#04121F",
    mid: "#071A2C",
    elevated: "#0B243B",
    surface: "#102D47",
    abyss: "#020A12",
  },
  aqua: {
    glow: "#2DE2E6",
    soft: "#7FF3F6",
    dim: "#178994",
    mist: "rgba(45, 226, 230, 0.14)",
  },
  teal: {
    godavari: "#0FA3B1",
    bright: "#18BFC9",
    deep: "#096873",
  },
  paddy: {
    green: "#7BD389",
    soft: "#A7E6B1",
    deep: "#3B8C4A",
  },
  sunrise: {
    amber: "#FFB454",
    warm: "#FF9E3D",
    muted: "#9B6A2A",
  },
  ink: {
    primary: "#ECF6FA",
    secondary: "#A5BED0",
    muted: "#7696AF",
    subtle: "#3E5A70",
  },
  hairline: {
    subtle: "rgba(143, 214, 232, 0.14)",
    default: "rgba(143, 214, 232, 0.22)",
    active: "rgba(45, 226, 230, 0.45)",
    amber: "rgba(255, 180, 84, 0.36)",
  },
} as const;

export const typography = {
  fonts: {
    display: [
      "var(--font-display)",
      "Fraunces",
      "Georgia",
      "var(--font-telugu)",
      "var(--font-devanagari)",
      "var(--font-tamil)",
      "serif",
    ],
    sans: [
      "var(--font-sans)",
      "Inter",
      "var(--font-telugu)",
      "var(--font-devanagari)",
      "var(--font-tamil)",
      "system-ui",
      "-apple-system",
      "sans-serif",
    ],
    mono: [
      "var(--font-mono)",
      "JetBrains Mono",
      "ui-monospace",
      "SFMono-Regular",
      "monospace",
    ],
  },
  scale: {
    hero: "clamp(2.85rem, 6.2vw, 6.25rem)",
    display: "clamp(2.1rem, 4.1vw, 4rem)",
    heading: "clamp(1.5rem, 2.5vw, 2.35rem)",
    subheading: "clamp(1.125rem, 1.5vw, 1.375rem)",
    body: "1rem",
    caption: "0.75rem",
  },
} as const;

export const spacing = {
  sectionY: "clamp(5.5rem, 11vw, 9.5rem)",
  gutter: "clamp(1.25rem, 4vw, 3.5rem)",
  containerMax: "84rem",
  hairline: "1px",
} as const;

export const radii = {
  none: "0px",
  xs: "2px",
  sm: "4px",
  md: "8px",
  lg: "14px",
  xl: "20px",
  pill: "9999px",
} as const;

export const shadows = {
  aquaGlow: "0 0 36px rgba(45, 226, 230, 0.18), 0 0 1px rgba(45, 226, 230, 0.55)",
  amberGlow: "0 0 32px rgba(255, 180, 84, 0.22), 0 0 1px rgba(255, 180, 84, 0.5)",
  glassPanel: "0 24px 64px rgba(2, 10, 18, 0.55), inset 0 1px 0 rgba(143, 214, 232, 0.14)",
} as const;

export const motion = {
  ease: {
    fluid: [0.22, 1, 0.36, 1] as const,
    snap: [0.19, 1, 0.22, 1] as const,
  },
  duration: {
    fast: 0.2,
    base: 0.45,
    slow: 0.85,
  },
} as const;

export const designTokens = {
  colors,
  typography,
  spacing,
  radii,
  shadows,
  motion,
} as const;

export type DesignTokens = typeof designTokens;
