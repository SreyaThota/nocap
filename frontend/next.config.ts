import type { NextConfig } from "next";
import createNextIntlPlugin from "next-intl/plugin";

// The browser talks to one origin: the web server passes /v1 on to the API (contracts/openapi.yaml,
// "same origin as the web app"). Read when the app is built, so the Docker build sets it.
const api = process.env.NOCAP_API_URL ?? "http://127.0.0.1:8000";
const dev = process.env.NODE_ENV !== "production";

// Nothing from another site: no fonts, scripts or trackers. Next needs its own inline scripts.
const csp = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${dev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data:",
  `connect-src 'self'${dev ? " ws:" : ""}`,
  "frame-ancestors 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "object-src 'none'",
].join("; ");

const config: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  async rewrites() {
    return [{ source: "/v1/:path*", destination: `${api}/v1/:path*` }];
  },
  async headers() {
    return [
      {
        source: "/((?!v1/).*)", // the API sets its own headers, with its own policy for KoSIT's report
        headers: [
          { key: "Content-Security-Policy", value: csp },
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "no-referrer" },
        ],
      },
    ];
  },
};

export default createNextIntlPlugin("./src/i18n/request.ts")(config);
