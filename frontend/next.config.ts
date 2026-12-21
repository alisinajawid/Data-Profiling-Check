import type { NextConfig } from "next";

// Where Next.js forwards /api/* requests (server side, never sent to the browser).
// The browser only talks to this site, so no cross-origin requests or CORS are needed,
// and browsers that block one local address calling another (the Claude browser pane)
// work too. Production: set BACKEND_URL to the AWS backend's HTTPS address.
const backendUrl = (process.env.BACKEND_URL ?? "http://localhost:8000").replace(/\/$/, "");

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  experimental: {
    // Uploads pass through the forwarding: a 10 MB file plus the form around it.
    proxyClientMaxBodySize: "12mb",
    // AI suggestions (A5) may try several providers in turn; the default 30 s would cut them off.
    proxyTimeout: 180_000,
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backendUrl}/api/:path*` }];
  },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
