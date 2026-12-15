import type { Metadata } from "next"
import { ThemeProvider } from "next-themes"
import { Toaster } from "@workspace/ui/components/sonner"

import "@fontsource-variable/inter/index.css"
import "@workspace/ui/globals.css"
import "./workspace.css"

import { ReminderProvider } from "@/components/ReminderProvider"
import { Workspace } from "./Sidebar"

export const metadata: Metadata = {
  title: "JobTracker",
  icons: {icon:"/icon.svg"},
  description: "Track and manage your job applications.",
}

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode
}>) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        {/* Parser-blocking on purpose: the runtime API port must exist before app modules read it. */}
        {/* eslint-disable-next-line @next/next/no-sync-scripts */}
        <script src="/runtime-config" />
      </head>
      <body className="min-h-screen bg-background text-foreground">
        <ThemeProvider attribute="class" defaultTheme="system" enableSystem disableTransitionOnChange>
          <ReminderProvider>
            <Workspace>{children}</Workspace>
          </ReminderProvider>
          <Toaster richColors />
        </ThemeProvider>
      </body>
    </html>
  )
}
