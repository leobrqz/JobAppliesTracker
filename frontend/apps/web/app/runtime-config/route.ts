// Static-friendly route so `next build` works for both dev/standalone and the
// static portable export. The portable Windows package serves /runtime-config
// from FastAPI on the loopback origin; dev falls back to NEXT_PUBLIC_API_URL.
export const dynamic = "force-static"
export const revalidate = 0

export function GET() {
  const apiUrl = (process.env.JOBTRACKER_API_URL ?? "").trim().replace(/\/$/, "")
  const payload = JSON.stringify({ apiUrl }).replace(/</g, "\\u003c")
  return new Response(`window.__JOBTRACKER_CONFIG__=${payload};`, {
    headers: {
      "Content-Type": "application/javascript; charset=utf-8",
      "Cache-Control": "no-store",
    },
  })
}
