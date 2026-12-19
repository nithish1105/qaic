import { NextResponse, type NextRequest } from "next/server";

interface JwtRoleHint {
  role?: string;
  exp?: number;
}

function decodeJwtHint(token: string | undefined): JwtRoleHint | null {
  if (!token) return null;
  const parts = token.split(".");
  if (parts.length !== 3) return null;
  try {
    const b64 = parts[1].replace(/-/g, "+").replace(/_/g, "/");
    const padded = b64 + "=".repeat((4 - (b64.length % 4)) % 4);
    const jsonStr = atob(padded);
    return JSON.parse(jsonStr) as JwtRoleHint;
  } catch {
    return null;
  }
}

function buildPermissionsPolicy(pathname: string): string {
  if (pathname.startsWith("/farmer")) {
    return "camera=(self), microphone=(self), geolocation=(self), payment=(), usb=()";
  }
  if (pathname.startsWith("/admin")) {
    return "camera=(), microphone=(self), geolocation=(), payment=(), usb=()";
  }
  if (pathname.startsWith("/map")) {
    return "camera=(), microphone=(), geolocation=(self), payment=(), usb=()";
  }
  return "camera=(), microphone=(), geolocation=(), payment=(), usb=()";
}

function applySecurityHeaders(response: NextResponse, request: NextRequest, nonce: string): NextResponse {
  const { pathname } = request.nextUrl;
  const apiUrl = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000";
  let apiOrigin = "http://localhost:8000 http://127.0.0.1:8000";
  try {
    const parsed = new URL(apiUrl);
    apiOrigin = `${parsed.origin} http://localhost:8000 http://127.0.0.1:8000`;
  } catch {
    // Keep safe localhost defaults
  }

  const isDev = process.env.NODE_ENV !== "production";
  // WebGL shaders + MapLibre worker blobs + statically prerendered Next.js hydration payloads
  const csp = [
    "default-src 'self'",
    `script-src 'self' 'unsafe-inline'${isDev ? " 'unsafe-eval'" : ""}`,
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob: https://s3.amazonaws.com",
    "font-src 'self' data:",
    "worker-src 'self' blob:",
    "child-src 'self' blob:",
    `connect-src 'self' ${apiOrigin} https://api.groq.com https://s3.amazonaws.com ws://localhost:3005 wss://localhost:3005`,
    "object-src 'none'",
    "frame-ancestors 'none'",
    "base-uri 'self'",
    "form-action 'self'",
  ].join("; ");

  response.headers.set("Content-Security-Policy", csp);
  response.headers.set("X-Nonce", nonce);
  response.headers.set("X-Content-Type-Options", "nosniff");
  response.headers.set("X-Frame-Options", "DENY");
  response.headers.set("Referrer-Policy", "strict-origin-when-cross-origin");
  response.headers.set("Permissions-Policy", buildPermissionsPolicy(pathname));
  if (!isDev) {
    response.headers.set("Strict-Transport-Security", "max-age=31536000; includeSubDomains");
  }
  return response;
}

export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  const nonceBytes = new Uint8Array(16);
  crypto.getRandomValues(nonceBytes);
  const nonce = btoa(String.fromCharCode(...nonceBytes));

  const isProtected =
    pathname.startsWith("/admin") ||
    pathname.startsWith("/farmer") ||
    pathname.startsWith("/profile");

  if (isProtected) {
    const accessToken = request.cookies.get("qwater_access")?.value;
    const refreshToken = request.cookies.get("qwater_refresh")?.value;

    if (!accessToken && !refreshToken) {
      const loginUrl = new URL("/login", request.url);
      if (pathname.startsWith("/farmer")) {
        loginUrl.searchParams.set("tab", "farmer");
      }
      loginUrl.searchParams.set("next", `${pathname}${search}`);
      return applySecurityHeaders(NextResponse.redirect(loginUrl), request, nonce);
    }

    const hint = decodeJwtHint(accessToken);
    if (hint?.exp && hint.exp * 1000 < Date.now() && !refreshToken) {
      const loginUrl = new URL("/login", request.url);
      if (pathname.startsWith("/farmer")) {
        loginUrl.searchParams.set("tab", "farmer");
      }
      loginUrl.searchParams.set("next", `${pathname}${search}`);
      return applySecurityHeaders(NextResponse.redirect(loginUrl), request, nonce);
    }

    // Authoritative cryptographic JWT + session + RBAC verification runs server-side in FastAPI
    if (hint?.role === "farmer" && pathname.startsWith("/admin")) {
      return applySecurityHeaders(NextResponse.redirect(new URL("/farmer", request.url)), request, nonce);
    }

    if (hint?.role && hint.role !== "farmer" && pathname.startsWith("/farmer")) {
      return applySecurityHeaders(NextResponse.redirect(new URL("/admin", request.url)), request, nonce);
    }
  }

  const requestHeaders = new Headers(request.headers);
  requestHeaders.set("x-nonce", nonce);
  return applySecurityHeaders(
    NextResponse.next({ request: { headers: requestHeaders } }),
    request,
    nonce
  );
}

export const config = {
  matcher: [
    "/((?!_next/static|_next/image|favicon.ico|icon.svg|opengraph-image|twitter-image|apple-icon|maplibre-gl-worker.mjs|manifest.webmanifest|sw.js|api/).*)",
  ],
};
