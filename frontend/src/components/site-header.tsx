import {
  CpuIcon,
  DnaIcon,
  HistoryIcon,
  KeyRoundIcon,
  LogOutIcon,
  MoonIcon,
  SunIcon,
  UserIcon,
} from "lucide-react"

import type { SettingsTab } from "@/components/profile-settings-dialog"
import { useTheme } from "@/components/theme-provider"
import { Avatar, AvatarFallback } from "@/components/ui/avatar"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Separator } from "@/components/ui/separator"
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs"

export type AppPage = "dashboard" | "test" | "history"

interface SiteHeaderProps {
  authenticated?: boolean
  activePage?: AppPage
  onNavigate?: (page: AppPage) => void
  onOpenSettings?: (tab: SettingsTab) => void
  ruRemaining?: number | null
  userName?: string | null
  userEmail?: string | null
  onSignOut?: () => void
  signingOut?: boolean
}

function getInitials(name: string | null | undefined, email: string | null | undefined): string {
  const source = (name ?? "").trim()
  if (source) {
    const parts = source.split(/\s+/).filter(Boolean)
    if (parts.length >= 2) {
      return `${parts[0][0]}${parts[1][0]}`.toUpperCase()
    }
    return source.slice(0, 2).toUpperCase()
  }
  return (email ?? "U").slice(0, 2).toUpperCase()
}

export function SiteHeader({
  authenticated = false,
  activePage = "dashboard",
  onNavigate,
  onOpenSettings,
  ruRemaining = null,
  userName = null,
  userEmail = null,
  onSignOut,
  signingOut = false,
}: SiteHeaderProps) {
  const { theme, setTheme } = useTheme()

  const resolvedIsDark =
    theme === "dark" ||
    (theme === "system" &&
      typeof window !== "undefined" &&
      window.matchMedia("(prefers-color-scheme: dark)").matches)

  function toggleTheme() {
    setTheme(resolvedIsDark ? "light" : "dark")
  }

  return (
    <header className="sticky top-0 z-30 w-full bg-background/95 backdrop-blur-sm">
      <div className="mx-auto flex h-14 max-w-7xl items-center justify-between gap-4 px-4 sm:px-6">
        {/* Left: Brand + Primary Tabs (Dashboard, Live Test) */}
        <div className="flex items-center gap-6">
          <button
            type="button"
            onClick={() => onNavigate?.("dashboard")}
            className="flex items-center gap-2.5 rounded-lg text-left outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <div
              aria-hidden="true"
              className="flex size-8 items-center justify-center rounded-lg bg-primary text-primary-foreground shadow-sm shadow-primary/30"
            >
              <DnaIcon className="size-4" />
            </div>
            <span className="text-sm font-semibold tracking-tight whitespace-nowrap">
              Quantum HBB Genomics
            </span>
          </button>

          {authenticated && onNavigate && (
            <Tabs
              value={activePage === "history" ? "" : activePage}
              onValueChange={(value) => {
                if (value === "dashboard" || value === "test") {
                  onNavigate(value)
                }
              }}
              className="hidden md:flex"
            >
              <TabsList variant="line" className="h-14">
                <TabsTrigger value="dashboard" className="px-3">
                  Dashboard
                </TabsTrigger>
                <TabsTrigger value="test" className="px-3">
                  Live Test
                </TabsTrigger>
              </TabsList>
            </Tabs>
          )}
        </div>

        {/* Far Right: History Tab + RU Pill + Theme + Profile Menu */}
        <div className="flex items-center gap-2">
          {authenticated && onNavigate && (
            <Button
              type="button"
              variant={activePage === "history" ? "secondary" : "ghost"}
              size="sm"
              className="hidden md:inline-flex"
              aria-current={activePage === "history" ? "page" : undefined}
              onClick={() => onNavigate("history")}
            >
              <HistoryIcon data-icon="inline-start" />
              History
            </Button>
          )}

          {authenticated && ruRemaining !== null && (
            <Badge
              variant="quantum"
              className="hidden tabular-nums sm:inline-flex"
            >
              <CpuIcon data-icon="inline-start" />
              {ruRemaining.toFixed(2)} RU
            </Badge>
          )}

          <Button
            type="button"
            variant="outline"
            size="icon"
            onClick={toggleTheme}
            aria-label={
              resolvedIsDark ? "Switch to light theme" : "Switch to dark theme"
            }
            title={resolvedIsDark ? "Light theme" : "Dark theme"}
          >
            {resolvedIsDark ? <SunIcon /> : <MoonIcon />}
          </Button>

          {authenticated && (
            <DropdownMenu>
              <DropdownMenuTrigger
                render={
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    className="rounded-full"
                    aria-label="Open profile menu"
                  />
                }
              >
                <Avatar size="default">
                  <AvatarFallback className="bg-primary/15 font-medium text-primary">
                    {getInitials(userName, userEmail)}
                  </AvatarFallback>
                </Avatar>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="w-60">
                <DropdownMenuGroup>
                  <DropdownMenuLabel className="flex flex-col gap-0.5 font-normal">
                    <span className="truncate text-sm font-medium text-foreground">
                      {userName ?? "Account"}
                    </span>
                    <span className="truncate text-xs text-muted-foreground">
                      {userEmail}
                    </span>
                  </DropdownMenuLabel>
                </DropdownMenuGroup>
                <DropdownMenuSeparator />
                <DropdownMenuGroup>
                  <DropdownMenuItem
                    onClick={() => onOpenSettings?.("profile")}
                  >
                    <UserIcon />
                    Profile &amp; RU Balance
                  </DropdownMenuItem>
                  <DropdownMenuItem
                    onClick={() => onOpenSettings?.("quantum")}
                  >
                    <KeyRoundIcon />
                    Quantum Env Settings
                  </DropdownMenuItem>
                </DropdownMenuGroup>
                <DropdownMenuSeparator />
                <DropdownMenuGroup>
                  <DropdownMenuItem
                    variant="destructive"
                    disabled={signingOut}
                    onClick={() => onSignOut?.()}
                  >
                    <LogOutIcon />
                    {signingOut ? "Signing out..." : "Sign out"}
                  </DropdownMenuItem>
                </DropdownMenuGroup>
              </DropdownMenuContent>
            </DropdownMenu>
          )}
        </div>
      </div>

      {/* Mobile Tab Navigation */}
      {authenticated && onNavigate && (
        <div className="px-4 pb-2 md:hidden">
          <Tabs
            value={activePage}
            onValueChange={(value) => {
              if (
                value === "dashboard" ||
                value === "test" ||
                value === "history"
              ) {
                onNavigate(value)
              }
            }}
          >
            <TabsList className="grid w-full grid-cols-3">
              <TabsTrigger value="dashboard">Dashboard</TabsTrigger>
              <TabsTrigger value="test">Live Test</TabsTrigger>
              <TabsTrigger value="history">History</TabsTrigger>
            </TabsList>
          </Tabs>
        </div>
      )}
      <Separator />
    </header>
  )
}
