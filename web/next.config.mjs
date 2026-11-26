// The browser only ever talks to this origin; /api and /healthz are proxied to the FastAPI
// service, so there is no CORS and the session cookie stays first-party.
const apiUrl = process.env.API_INTERNAL_URL || "http://localhost:8100";

/** @type {import('next').NextConfig} */
const nextConfig = {
  output: "standalone",
  poweredByHeader: false,
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${apiUrl}/api/:path*` },
      { source: "/healthz", destination: `${apiUrl}/healthz` },
    ];
  },
};

export default nextConfig;
