import type { NextConfig } from "next";

// Uploaded staff photos live on the API; the browser asks for them on this site's own origin.
const apiOrigin = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:5000/api").replace(/\/api\/?$/, "");

const nextConfig: NextConfig = {
  async rewrites() {
    return [{ source: "/api/uploads/:path*", destination: `${apiOrigin}/api/uploads/:path*` }];
  },
  allowedDevOrigins: ["127.0.0.1"],
  turbopack: {
    root: __dirname,
  },
};

export default nextConfig;
