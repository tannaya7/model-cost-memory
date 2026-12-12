import type { ButtonHTMLAttributes, ReactNode } from "react";
import { Button } from "../../../ui/primitives";
import type { HintKey } from "../copy";
import { Explain } from "../shared/Explain";

/** A button that says what it does, with its hover hint right beside it. `about` names it for a screen reader. */
export function HintButton({ hint, about, children, variant, size = "sm", ...rest }: Omit<ButtonHTMLAttributes<HTMLButtonElement>, "children"> & { hint: HintKey; about: string; children?: ReactNode; variant?: "primary" | "secondary" | "ghost" | "danger"; size?: "sm" | "md" }) {
  return (
    <span className="inline-flex items-center gap-1">
      <Button variant={variant} size={size} {...rest}>{children ?? about}</Button>
      <Explain id={hint} about={about} />
    </span>
  );
}
