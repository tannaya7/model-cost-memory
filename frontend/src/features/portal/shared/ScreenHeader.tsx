import type { ReactNode } from "react";
import { SUBTITLES, TITLES, type SubtitleKey } from "../copy";

/** The title of a screen and, under it, one line saying who the page is for (from the glossary). */
export function ScreenHeader({ screen, title, subtitle, actions }: { screen: SubtitleKey; title?: string; subtitle?: string; actions?: ReactNode }) {
  return (
    <header className="flex flex-wrap items-start justify-between gap-3">
      <div className="min-w-0">
        <h1 className="break-words text-2xl font-semibold tracking-tight text-ink">{title ?? TITLES[screen]}</h1>
        <p className="mt-1 max-w-2xl text-sm text-dim" data-subtitle={screen}>{subtitle ?? SUBTITLES[screen]}</p>
      </div>
      {actions && <div className="flex min-w-0 max-w-full flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}
