import { resolve } from "node:path";

const root = resolve(process.cwd(), "../..");
export default {
  poweredByHeader: false,
  outputFileTracingRoot: root,
  turbopack: { root },
  experimental: { cpus: 2 },
  async headers() {
    return [{
      source: "/:path*",
      headers: [
        { key: "X-Robots-Tag", value: "noindex, nofollow, noarchive" },
        { key: "Referrer-Policy", value: "no-referrer" },
      ],
    }];
  },
};
