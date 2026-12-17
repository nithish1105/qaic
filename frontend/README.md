# Q-WATER AP — Web Application

Cinematic 3D foundation, design system, and multilingual web application for **Q-WATER AP** (Quantum-Assisted Dynamic Water Allocation and Decision Support System for Andhra Pradesh).

## Quick start

```sh
cd frontend
npm install
npm run dev
```

Open `http://localhost:3000`.

## Folder structure

```text
frontend/
├── messages/                 # next-intl translations (en, te, hi, ta)
├── src/
│   ├── app/
│   │   ├── (marketing)/      # Landing experience at /
│   │   ├── admin/            # /admin portal stub ("Coming next")
│   │   ├── farmer/           # /farmer portal stub ("Coming next")
│   │   ├── [section]/        # Existing pilot workspace (/dashboard, /network, ...)
│   │   ├── api/              # App Router API routes (/api/health, /api/locale)
│   │   ├── layout.tsx        # Root layout with Google fonts & NextIntlClientProvider
│   │   └── globals.css       # Tailwind CSS v4 + Q-WATER AP ocean theme
│   ├── components/
│   │   ├── landing/          # Hero, Scroll Story, Stats, Portals, Honest Notes, Footer
│   │   ├── three/            # Lazy-loaded Three.js / R3F Andhra Pradesh 3D scene + GLSL shaders
│   │   ├── ui/               # Button (magnetic), GlassPanel, SectionHeading, AnimatedCounter
│   │   ├── custom-cursor.tsx
│   │   ├── language-switcher.tsx
│   │   ├── loading-screen.tsx
│   │   └── portal-stub.tsx
│   ├── i18n/                 # Cookie & Accept-Language locale resolution
│   ├── lib/
│   │   ├── design-tokens.ts  # Palette, typography, spacing, motion, shadows
│   │   ├── device-capabilities.ts # WebGL / low-power / reduced-motion detection
│   │   └── utils.ts
│   └── server/               # Server-side demonstration telemetry & constants
├── tailwind.config.ts        # Tailwind config bound to design-tokens.ts
└── next.config.ts            # Next.js + next-intl plugin configuration
```

## Build & verification

```sh
npm run lint
npx tsc --noEmit
npm run build
```

## Deploy to Vercel

1. Push the repository to GitHub/GitLab/Bitbucket.
2. Create a new project in the Vercel dashboard and set the **Root Directory** to `frontend`.
3. Vercel automatically detects Next.js (`npm install`, `npm run build`).
4. Optional environment variables for connected backend/GIS layers:
   - `NEXT_PUBLIC_API_URL` (FastAPI backend URL, defaults to `http://localhost:8000/api/v1`)
   - `NEXT_PUBLIC_MAP_STYLE`
   - `NEXT_PUBLIC_APSAC_WMS_URL`
   - `NEXT_PUBLIC_APSAC_WMS_LAYER`
5. Or deploy directly from the CLI:

```sh
cd frontend
npx vercel
```
