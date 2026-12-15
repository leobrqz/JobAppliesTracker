"use client"

import { useEffect, useState, type ReactNode } from "react"
import Link from "next/link"
import { usePathname, useRouter } from "next/navigation"
import { useTheme } from "next-themes"
import {
  BookmarkPlus,
  BriefcaseBusiness,
  Building2,
  CalendarClock,
  CalendarDays,
  CircleUserRound,
  Command as CommandIcon,
  FilePenLine,
  Layers3,
  LayoutDashboard,
  Library,
  MessagesSquare,
  Menu,
  Monitor,
  Moon,
  PanelLeft,
  Plus,
  Search,
  Settings2,
  Sun,
  TrendingUp,
} from "lucide-react"
import {
  Dialog,
  DialogContent,
  DialogTitle,
  DialogTrigger,
} from "@workspace/ui/components/dialog"
import {
  Command,
  CommandInput,
  CommandList,
  CommandGroup,
  CommandItem,
  CommandEmpty,
} from "@workspace/ui/components/command"
import { ReminderBell } from "@/components/ReminderBell"
import { usePreference } from "@/hooks/usePreference"
import { preloadRoute } from "@/lib/route-preload"

const groups = {
  "Job search": [
    { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
    { href: "/applications", label: "Applications", icon: BriefcaseBusiness },
    { href: "/interviews", label: "Interviews", icon: CalendarClock },
    { href: "/calendar", label: "Calendar", icon: CalendarDays },
  ],
  Workspace: [
    { href: "/studio", label: "Resume studio", icon: FilePenLine },
    { href: "/assistant", label: "Assistant", icon: MessagesSquare },
    { href: "/insights", label: "Insights", icon: TrendingUp },
  ],
  Library: [
    { href: "/profile", label: "Profile", icon: CircleUserRound },
    { href: "/knowledge", label: "Knowledge", icon: Library },
    { href: "/companies", label: "Companies", icon: Building2 },
    { href: "/platforms", label: "Platforms", icon: Layers3 },
  ],
}
const settings = { href: "/settings", label: "Settings", icon: Settings2 }
const pages = [...Object.values(groups).flat(), settings]
const actions = [
  { href: "/applications#new", label: "New application", icon: Plus },
  { href: "/applications#save", label: "Save a job", icon: BookmarkPlus },
]
function Navigation({
  close,
  commands,
}: {
  close?: () => void
  commands: () => void
}) {
  const path = usePathname()
  function link({ href, label, icon: Icon }: typeof settings) {
    return (
      <Link
        key={href}
        href={href}
        title={label}
        aria-label={label}
        onClick={close}
        onPointerEnter={() => preloadRoute(href)}
        onFocus={() => preloadRoute(href)}
        onTouchStart={() => preloadRoute(href)}
        className="nav-item"
        aria-current={path === href ? "page" : undefined}
      >
        <Icon />
        <span>{label}</span>
      </Link>
    )
  }
  return (
    <nav aria-label="Main" className="side-nav">
      <Link
        href="/dashboard"
        onClick={close}
        className="brand"
        aria-label="JobTracker home"
      >
        <i aria-hidden />
        <span>JobTracker</span>
      </Link>
      <button
        className="nav-item find"
        aria-label="Quick find commands"
        title="Commands (Ctrl + K)"
        onClick={() => {
          close?.()
          commands()
        }}
      >
        <Search />
        <span>Quick find</span>
        <kbd>Ctrl K</kbd>
      </button>
      <div className="nav-scroll">
        {Object.entries(groups).map(([group, items]) => (
          <div key={group} className="nav-group">
            <p>{group}</p>
            {items.map(link)}
          </div>
        ))}
      </div>
      <div className="nav-footer">{link(settings)}</div>
    </nav>
  )
}

function Palette({
  open,
  setOpen,
}: {
  open: boolean
  setOpen: (value: boolean) => void
}) {
  const router = useRouter()
  const { setTheme } = useTheme()
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent
        className="overflow-hidden p-0 sm:max-w-lg"
        showCloseButton={false}
      >
        <DialogTitle className="sr-only">Quick find</DialogTitle>
        <Command label="Quick find">
          <CommandInput placeholder="Find a page or action…" />
          <CommandList className="max-h-[60dvh]">
            <CommandEmpty>No matching pages or actions.</CommandEmpty>
            {Object.entries({ Pages: pages, Actions: actions }).map(
              ([group, items]) => (
                <CommandGroup heading={group} key={group}>
                  {items.map(({ href, label, icon: Icon }) => (
                    <CommandItem
                      key={href}
                      onSelect={() => {
                        setOpen(false)
                        if (href.startsWith(window.location.pathname + "#"))
                          window.location.hash = href.split("#")[1] ?? ""
                        else router.push(href)
                      }}
                    >
                      <Icon />
                      {label}
                    </CommandItem>
                  ))}
                </CommandGroup>
              )
            )}
            <CommandGroup heading="Appearance">
              <CommandItem
                onSelect={() => {
                  setTheme("system")
                  setOpen(false)
                }}
              >
                <Monitor />
                Use system theme
              </CommandItem>
            </CommandGroup>
          </CommandList>
          <div className="flex items-center gap-2 border-t p-2 text-xs text-muted-foreground">
            <CommandIcon className="size-4" /> ↑ ↓ Navigate · Enter to select ·
            Esc to close
          </div>
        </Command>
      </DialogContent>
    </Dialog>
  )
}

export function Workspace({ children }: { children: ReactNode }) {
  const path = usePathname()
  const current = pages.find((item) => item.href === path)
  const [collapsed, setCollapsed] = usePreference("navigation.collapsed", false)
  const [drawer, setDrawer] = useState(false)
  const [open, setOpen] = useState(false)
  const { resolvedTheme, setTheme } = useTheme()

  useEffect(() => {
    let cancelled = false
    let idleId: number | undefined
    let timeoutId: number | undefined
    type IdleWindow = Window & {
      requestIdleCallback?: (callback: () => void, options?: { timeout?: number }) => number
      cancelIdleCallback?: (id: number) => void
    }
    const scheduleIdle = () => {
      if (cancelled) return
      const idleWindow = window as IdleWindow
      if (typeof idleWindow.requestIdleCallback === "function") {
        idleId = idleWindow.requestIdleCallback(() => {
          if (!cancelled) preloadRoute("/applications")
        }, { timeout: 1500 })
      } else {
        timeoutId = window.setTimeout(() => {
          if (!cancelled) preloadRoute("/applications")
        }, 600)
      }
    }
    if (document.readyState === "complete") {
      scheduleIdle()
    } else {
      window.addEventListener("load", scheduleIdle, { once: true })
    }
    return () => {
      cancelled = true
      window.removeEventListener("load", scheduleIdle)
      const idleWindow = window as IdleWindow
      if (idleId !== undefined && typeof idleWindow.cancelIdleCallback === "function") {
        idleWindow.cancelIdleCallback(idleId)
      }
      if (timeoutId !== undefined) window.clearTimeout(timeoutId)
    }
  }, [])

  useEffect(() => {
    function shortcut(e: KeyboardEvent) {
      if (!e.ctrlKey && !e.metaKey) return
      if (
        e.key.toLowerCase() === "k" &&
        !document.querySelector('[role="dialog"],[role="alertdialog"]')
      ) {
        e.preventDefault()
        setOpen(true)
      }
      if (
        e.key.toLowerCase() === "b" &&
        window.matchMedia("(min-width: 768px)").matches &&
        !(
          e.target instanceof HTMLInputElement ||
          e.target instanceof HTMLTextAreaElement
        )
      ) {
        e.preventDefault()
        setCollapsed(!collapsed)
      }
    }
    window.addEventListener("keydown", shortcut)
    return () => window.removeEventListener("keydown", shortcut)
  }, [collapsed, setCollapsed])

  const toggle = collapsed ? "Expand sidebar" : "Collapse sidebar"
  return (
    <div className="flex h-dvh overflow-hidden">
      <a
        href="#content"
        className="sr-only focus:not-sr-only focus:fixed focus:z-50 focus:bg-card focus:p-3"
      >
        Skip to content
      </a>
      <aside className="rail hidden md:block" data-compact={collapsed}>
        <Navigation commands={() => setOpen(true)} />
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="topbar">
          <button
            className="hidden md:grid"
            title={toggle + " (Ctrl + B)"}
            aria-label={toggle}
            aria-expanded={!collapsed}
            onClick={() => setCollapsed(!collapsed)}
          >
            <PanelLeft />
          </button>
          <Dialog open={drawer} onOpenChange={setDrawer}>
            <DialogTrigger
              className="grid md:hidden"
              aria-label="Open navigation"
            >
              <Menu />
            </DialogTrigger>
            <DialogContent className="mobile-nav">
              <DialogTitle className="sr-only">Navigation</DialogTitle>
              <Navigation
                close={() => setDrawer(false)}
                commands={() => setOpen(true)}
              />
            </DialogContent>
          </Dialog>
          <div className="crumb">
            <strong>{current?.label}</strong>
          </div>
          <button
            className="grid md:hidden"
            title="Quick find"
            aria-label="Commands"
            onClick={() => setOpen(true)}
          >
            <Search />
          </button>
          <button
            className="grid"
            title="Toggle theme"
            aria-label="Toggle theme"
            onClick={() =>
              setTheme(resolvedTheme === "dark" ? "light" : "dark")
            }
          >
            <Sun className="hidden dark:block" />
            <Moon className="dark:hidden" />
          </button>
          <ReminderBell />
        </header>
        <main
          id="content"
          tabIndex={-1}
          className="min-h-0 flex-1 overflow-auto outline-none"
        >
          <div key={path} className="page" data-route={path}>
            {children}
          </div>
        </main>
      </div>
      <Palette open={open} setOpen={setOpen} />
    </div>
  )
}
