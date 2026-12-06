/** Copy text to the clipboard and say honestly whether it worked.
 *  A browser can refuse (no permission, an insecure page, an old browser). Then we try the older way,
 *  and if that fails too we return false so the screen can show the text for the person to copy by hand. */
export async function copyText(text: string): Promise<boolean> {
  try {
    if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    /* refused: fall through to the older way */
  }
  try {
    if (typeof document === "undefined") return false;
    const box = document.createElement("textarea");
    box.value = text;
    box.setAttribute("readonly", "");
    box.style.position = "fixed";
    box.style.opacity = "0";
    document.body.appendChild(box);
    box.select();
    const ok = typeof document.execCommand === "function" && document.execCommand("copy");
    document.body.removeChild(box);
    return Boolean(ok);
  } catch {
    return false;
  }
}

/** Offer a text file for download. Returns false when the browser cannot (never throws). */
export function downloadText(filename: string, text: string, type = "text/csv"): boolean {
  try {
    if (typeof URL === "undefined" || typeof URL.createObjectURL !== "function") return false;
    const url = URL.createObjectURL(new Blob([text], { type }));
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
    return true;
  } catch {
    return false;
  }
}

/** A cell for a spreadsheet file: quoted when needed, and never starting with a character a spreadsheet would run as a formula. */
export function csvCell(value: string): string {
  const safe = /^[=+\-@\t\r]/.test(value) ? `'${value}` : value;
  return /[",\n\r]/.test(safe) ? `"${safe.replace(/"/g, '""')}"` : safe;
}

/** Make a link from the server absolute, so it works when pasted into chat. */
export function absoluteLink(link: string): string {
  if (/^https?:\/\//i.test(link)) return link;
  const origin = typeof window !== "undefined" ? window.location.origin : "";
  return `${origin}${link.startsWith("/") ? "" : "/"}${link}`;
}
