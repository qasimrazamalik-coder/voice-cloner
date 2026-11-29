/** Security headers for every response. The Content-Security-Policy is set per request in middleware.ts (it carries a nonce). */
const securityHeaders = [
  { key: "Strict-Transport-Security", value: "max-age=63072000; includeSubDomains" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  // No Referer at all, so nothing about the page (or a backend address) leaks to fonts or to the backend.
  { key: "Referrer-Policy", value: "no-referrer" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Permissions-Policy", value: "microphone=(self), camera=(), geolocation=()" },
];

/** @type {import('next').NextConfig} */
export default {
  reactStrictMode: true,
  // Pages render per request (the CSP nonce needs it). Keep <title> in the initial <head> as it was when pages were static,
  // instead of streaming it in after hydration, where it would overwrite the title the Shell sets for the chosen language.
  htmlLimitedBots: /.*/,
  async headers() { return [{ source: "/:path*", headers: securityHeaders }]; },
};
