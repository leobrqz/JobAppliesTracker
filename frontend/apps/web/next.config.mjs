import path from "node:path"

const standalone = process.env.NEXT_STANDALONE === "1"
const staticExport = process.env.NEXT_STATIC_EXPORT === "1"

/** @type {import('next').NextConfig} */
const nextConfig = {
  devIndicators: false,
  transpilePackages: ["@workspace/ui"],
  output: standalone ? "standalone" : staticExport ? "export" : undefined,
  outputFileTracingRoot: standalone ? path.join(process.cwd(), "../..") : undefined,
  images: staticExport ? { unoptimized: true } : undefined,
  trailingSlash: staticExport ? false : undefined,
}

export default nextConfig
