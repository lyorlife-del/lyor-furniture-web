import path from "node:path";
import type { NextConfig } from "next";

const config: NextConfig = {
  transpilePackages: ["@lyor/ui"],
  ...(process.env.LYOR_WEB_STANDALONE === "true" && {
    output: "standalone",
    outputFileTracingRoot: path.resolve(__dirname, "../.."),
  }),
};

export default config;
