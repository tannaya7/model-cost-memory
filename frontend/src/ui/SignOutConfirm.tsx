/** Signing out always asks first. One shared control for every place that can sign you out (the menu, the projects page, the welcome page), so
 *  none of them can end your session with a single stray click. The first button is the safe one ("Stay signed in"); nothing is sent until you
 *  confirm; and it says what signing out does. */
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useLogout } from "../features/auth/hooks/useAuth";
import { InlineConfirm } from "./InlineConfirm";
import { Button } from "./primitives";

export const SIGN_OUT_QUESTION = "Sign out of TokenHeron?";
export const SIGN_OUT_DETAIL = "This signs you out on every device. Your projects and your recorded calls stay saved, and you can sign in again at any time.";

export function SignOutConfirm({
  to = "/",
  triggerLabel = "Sign out",
  triggerClassName,
  question = SIGN_OUT_QUESTION,
  confirmLabel = "Sign out",
  onSignedOut,
}: {
  /** Where to go once signed out. */
  to?: string;
  triggerLabel?: string;
  /** With a class, the trigger is a plain button styled by the caller; without one it is a small quiet button. */
  triggerClassName?: string;
  question?: string;
  confirmLabel?: string;
  /** For a page that stays open after signing out and must redraw itself. */
  onSignedOut?: () => void;
}) {
  const [asking, setAsking] = useState(false);
  const logout = useLogout();
  const navigate = useNavigate();
  const confirm = async () => {
    try {
      await logout.mutateAsync();
    } catch {
      /* signed out either way */
    }
    navigate(to);
    onSignedOut?.();
  };
  if (!asking) {
    return triggerClassName ? (
      <button type="button" className={triggerClassName} aria-haspopup="dialog" onClick={() => setAsking(true)}>{triggerLabel}</button>
    ) : (
      <Button size="sm" variant="ghost" aria-haspopup="dialog" onClick={() => setAsking(true)}>{triggerLabel}</Button>
    );
  }
  return (
    <InlineConfirm
      label="Confirm signing out"
      confirmLabel={confirmLabel}
      cancelLabel="Stay signed in"
      busy={logout.isPending}
      busyLabel="Signing out…"
      onCancel={() => setAsking(false)}
      onConfirm={confirm}
    >
      <p className="font-semibold text-ink">{question}</p>
      <p className="mt-1">{SIGN_OUT_DETAIL}</p>
    </InlineConfirm>
  );
}
