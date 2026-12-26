import { isTauri } from "@tauri-apps/api/core";
import { openUrl } from "@tauri-apps/plugin-opener";
import { type MouseEvent, useState } from "react";
import { Backdrop } from "@/components/Backdrop";
import type { Photo } from "@/lib/api";
import { photoShown } from "@/lib/scenery";
import { cn } from "@/lib/utils";

const UNSPLASH = "https://unsplash.com/?utm_source=macro_terminal&utm_medium=referral";

/** In the desktop app a link opens in the browser of Windows. */
function outside(event: MouseEvent<HTMLAnchorElement>) {
  if (!isTauri()) return;
  event.preventDefault();
  void openUrl(event.currentTarget.href);
}

/**
 * Behind the start screen: the drawn background, and over it a darkened photo once it is there.
 * Without a photo, a key or the internet the drawing stays. The photo's photographer is named.
 */
export function Wallpaper({ photo }: { photo?: Photo }) {
  const [loaded, setLoaded] = useState("");
  const shows = Boolean(photo) && loaded === photo!.url;
  return (
    <>
      <Backdrop />
      {photo && (
        <div aria-hidden className={cn("absolute inset-0 transition-opacity duration-700", !shows && "opacity-0")}>
          <img
            key={photo.url}
            src={photo.url}
            alt=""
            className="drift absolute inset-0 h-full w-full object-cover"
            onLoad={() => {
              setLoaded(photo.url);
              photoShown(photo);
            }}
          />
          <div className="absolute inset-0 bg-background opacity-60" />
        </div>
      )}
      {photo && shows && (
        <p className="absolute right-2 bottom-2 z-10 rounded-md bg-card px-2 py-1 text-xs text-muted-foreground shadow-panel">
          Photo by{" "}
          <a href={photo.author_url} target="_blank" rel="noreferrer" onClick={outside} className="underline hover:text-foreground">
            {photo.author}
          </a>{" "}
          on{" "}
          <a href={UNSPLASH} target="_blank" rel="noreferrer" onClick={outside} className="underline hover:text-foreground">
            Unsplash
          </a>
        </p>
      )}
    </>
  );
}
