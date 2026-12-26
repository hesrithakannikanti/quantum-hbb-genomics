import { useState } from "react"
import { BadgeCheckIcon, LogOutIcon, MailIcon, UserIcon } from "lucide-react"

import { logoutUser, type AuthUser } from "@/lib/api"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { Separator } from "@/components/ui/separator"
import { Spinner } from "@/components/ui/spinner"

interface SignedInCardProps {
  user: AuthUser
  onSignedOut: () => void
}

export function SignedInCard({ user, onSignedOut }: SignedInCardProps) {
  const [signingOut, setSigningOut] = useState(false)

  async function handleSignOut() {
    setSigningOut(true)
    try {
      await logoutUser()
    } finally {
      setSigningOut(false)
      onSignedOut()
    }
  }

  return (
    <Card className="w-full max-w-md">
      <CardHeader>
        <div className="flex items-start justify-between gap-3">
          <div className="flex flex-col gap-1">
            <CardTitle>Signed in</CardTitle>
            <CardDescription>
              Your session is managed securely by the backend.
            </CardDescription>
          </div>
          <Badge variant={user.email_verified ? "secondary" : "outline"}>
            <BadgeCheckIcon data-icon="inline-start" />
            {user.email_verified ? "Verified" : "Unverified"}
          </Badge>
        </div>
      </CardHeader>

      <CardContent className="flex flex-col gap-3">
        <div className="flex items-center gap-2.5 text-sm">
          <UserIcon
            aria-hidden="true"
            className="size-4 shrink-0 text-muted-foreground"
          />
          <span className="truncate font-medium">{user.name}</span>
        </div>
        <Separator />
        <div className="flex items-center gap-2.5 text-sm text-muted-foreground">
          <MailIcon aria-hidden="true" className="size-4 shrink-0" />
          <span className="truncate">{user.email}</span>
        </div>
      </CardContent>

      <CardFooter>
        <Button
          type="button"
          variant="outline"
          className="w-full"
          disabled={signingOut}
          onClick={handleSignOut}
        >
          {signingOut ? (
            <Spinner data-icon="inline-start" />
          ) : (
            <LogOutIcon data-icon="inline-start" />
          )}
          {signingOut ? "Signing out..." : "Sign out"}
        </Button>
      </CardFooter>
    </Card>
  )
}
