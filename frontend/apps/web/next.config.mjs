import path from "node:path"

/** @type {import('next').NextConfig} */
const nextConfig = {
  devIndicators: false,
  transpilePackages: ["@workspace/ui"],
  output: process.env.NEXT_STANDALONE === "1" ? "standalone" : undefined,
  outputFileTracingRoot:
    process.env.NEXT_STANDALONE === "1"
      ? path.join(process.cwd(), "../..")
      : undefined,
}

export default nextConfig
