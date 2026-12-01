import type { NextConfig } from "next";

const apiOrigin = new URL(process.env.LABLOCK_API_ORIGIN ?? "http://127.0.0.1:8788");
if ((apiOrigin.protocol !== "https:" &&
     (apiOrigin.protocol !== "http:" || !["localhost", "127.0.0.1", "[::1]"].includes(apiOrigin.hostname))) ||
    apiOrigin.username || apiOrigin.password || apiOrigin.pathname !== "/" || apiOrigin.search || apiOrigin.hash) {
  throw new Error("LABLOCK_API_ORIGIN must be a loopback HTTP or trusted HTTPS origin.");
}

const config: NextConfig = {
  poweredByHeader: false,
  devIndicators: false,
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiOrigin.origin}/api/:path*` }];
  },
  async headers() {
    return [{
      source: "/:path*",
      headers: [
        { key: "Referrer-Policy", value: "no-referrer" },
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "X-Frame-Options", value: "DENY" },
        { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
      ],
    }];
  },
};
export default config;
