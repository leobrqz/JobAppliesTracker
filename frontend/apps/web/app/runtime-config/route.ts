export const dynamic = "force-dynamic"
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
