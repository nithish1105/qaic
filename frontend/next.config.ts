import type { NextConfig } from "next";
import createNextIntlPlugin from "next-intl/plugin";

const withNextIntl = createNextIntlPlugin("./src/i18n/request.ts");

const nextConfig: NextConfig = {
  poweredByHeader: false,
  reactStrictMode: true,
  output: "standalone",
  compress: true,
  images: {
    formats: ["image/avif", "image/webp"],
  },
  experimental: {
    optimizePackageImports: ["lucide-react", "recharts", "d3", "@tanstack/react-table"],
  },
  async redirects() {
    return [
      {
        source: "/farmer/login",
        destination: "/login?tab=farmer&next=/farmer",
        permanent: false,
      },
      {
        source: "/farmer-login",
        destination: "/login?tab=farmer&next=/farmer",
        permanent: false,
      },
    ];
  },
  async rewrites() {
    const rawOrigin = (
      process.env.BACKEND_URL ||
      process.env.NEXT_PUBLIC_API_BASE_URL ||
      ""
    )
      .trim()
      .replace(/\/api\/v1\/?$/, "")
      .replace(/\/$/, "");
    if (!rawOrigin) {
      return [];
    }
    return [
      {
        source: "/api/v1/:path*",
        destination: `${rawOrigin}/api/v1/:path*`,
      },
      {
        source: "/health/:path*",
        destination: `${rawOrigin}/health/:path*`,
      },
    ];
  },
  async headers() {
    return [
      {
        source: "/(data|pmtiles)/:path*",
        headers: [
          {
            key: "Cache-Control",
            value: "public, max-age=86400, stale-while-revalidate=604800",
          },
        ],
      },
      {
        source: "/(maplibre-gl-worker.mjs|manifest.webmanifest|icon.svg)",
        headers: [
          {
            key: "Cache-Control",
            value: "public, max-age=86400, stale-while-revalidate=604800",
          },
        ],
      },
    ];
  },
};

export default withNextIntl(nextConfig);
