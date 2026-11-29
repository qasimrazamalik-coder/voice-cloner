import { NextRequest, NextResponse } from "next/server";

/** Content-Security-Policy with a fresh nonce per page load. Next.js reads the nonce from the request's CSP header and puts it on
 *  its own inline scripts (the RSC payload) and on every script tag it renders; the layout adds it to the theme/language/connect
 *  boot script. A nonce, not a hash, because Next's inline payload scripts differ per page and per build.
 *  connect-src / media-src stay open to any http(s) origin: each user points the studio at their own backend (often http://127.0.0.1:8000). */
function csp(nonce: string, dev = process.env.NODE_ENV !== "production"): string {
  return [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${dev ? " 'unsafe-eval'" : ""}`,
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
    "font-src 'self' https://fonts.gstatic.com",
    "img-src 'self' data: blob:",
    "media-src 'self' blob: http: https:",
    "connect-src 'self' http: https: ws: wss:",
    "frame-ancestors 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "object-src 'none'",
  ].join("; ");
}

export function middleware(req: NextRequest) {
  const nonce = btoa(crypto.randomUUID());
  const policy = csp(nonce);
  const headers = new Headers(req.headers);
  headers.set("x-nonce", nonce);
  headers.set("content-security-policy", policy);
  const res = NextResponse.next({ request: { headers } });
  res.headers.set("Content-Security-Policy", policy);
  return res;
}

export const config = {
  // Pages only: static assets and the icon need no policy, and router prefetches reuse the page's.
  matcher: [{
    source: "/((?!_next/static|_next/image|favicon.ico|icon.svg).*)",
    missing: [{ type: "header", key: "next-router-prefetch" }, { type: "header", key: "purpose", value: "prefetch" }],
  }],
};
