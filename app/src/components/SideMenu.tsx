import { Logo } from "@/components/Logo";
import { PageLink } from "@/components/PageLink";
import { screenPath } from "@/lib/address";
import { SCREENS, type ScreenId } from "@/lib/screens";
import { cn } from "@/lib/utils";

/** Simple line drawings on a grid of 24 by 24. */
const ICONS: Partial<Record<ScreenId, string>> = {
  markets: "M6 3v3M6 15v3M4 6h4v9H4zM17 6v3M17 17v4M15 9h4v8h-4z",
  charts: "M4 4v16h16M8 9v2M8 15v2M7 11h2v4H7zM13 6v2M13 13v2M12 8h2v5h-2zM18 5v1.5M18 11v2M17 6.5h2V11h-2z",
  news: "M4 5h13v14H6a2 2 0 0 1-2-2zM17 9h3v8a2 2 0 0 1-2 2M7.5 9h6M7.5 12.5h6M7.5 16h3",
  sentiment: "M3.5 17.5a8.5 8.5 0 0 1 17 0M12 17.5l4-5M10.8 17.5a1.2 1.2 0 1 0 2.4 0 1.2 1.2 0 0 0-2.4 0zM5.5 11.5l1.5 1M12 9v2M18.5 11.5l-1.5 1",
  calendar: "M4 6h16v14H4zM4 10.5h16M8 3.5V7M16 3.5V7M8 14h2M14 14h2M8 17h2",
  macro: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM3 12h18M12 3c-6.5 5.5-6.5 12.5 0 18M12 3c6.5 5.5 6.5 12.5 0 18",
  predictions: "M4 19h16M5 15l4.5-5 3.5 3 6-7M14.5 6H19v4.5",
  signals: "M4 9h16M4 15h7M7 12h3l3 3 6-10M15 5h4v4",
  paper: "M4 8h16v11H4zM9 8V5h6v3M7.5 15.5l3-3 2.5 2 3.5-3.5",
  knowledge: "M12 6.5c-2.5-1.7-5.5-1.7-8.5-1v13c3-.7 6-.7 8.5 1 2.5-1.7 5.5-1.7 8.5-1v-13c-3-.7-6-.7-8.5 1zM12 6.5v13",
  capture: "M7 3.5h10V21l-5-4-5 4zM12 7.5v5M9.5 10h5",
  settings: "M4 7h9M17 7h3M13 5v4M4 12h3M11 12h9M7 10v4M4 17h10M18 17h2M14 15v4",
};
/** A screen that is added later has a plain dot until it gets a drawing. */
const DOT = "M12 10a2 2 0 1 0 0 4 2 2 0 0 0 0-4z";

/** The screens, on the left of the window. Settings stands at the bottom. */
export function SideMenu({ screen, onScreen }: { screen: ScreenId; onScreen: (id: ScreenId) => void }) {
  return (
    <nav aria-label="Screens" className="flex w-20 shrink-0 flex-col items-center gap-1 overflow-y-auto pt-1.5 pb-2">
      <PageLink to={screenPath("markets")} aria-label="Home" title="Home" onOpen={() => onScreen("markets")} className="mb-1 shrink-0 rounded-lg p-1.5 hover:bg-card">
        <Logo className="h-7 w-7" />
      </PageLink>
      {SCREENS.map((s) => {
        const active = s.id === screen;
        return (
          <PageLink
            key={s.id}
            to={screenPath(s.id)}
            aria-current={active ? "page" : undefined}
            onOpen={() => onScreen(s.id)}
            className={cn(
              "flex w-18 shrink-0 flex-col items-center gap-1 rounded-lg py-1.5 text-muted-foreground hover:bg-card hover:text-foreground",
              active && "bg-selected text-primary hover:bg-selected hover:text-primary",
              s.id === "settings" && "mt-auto",
            )}
          >
            <svg viewBox="0 0 24 24" aria-hidden className="size-6" fill="none" stroke="currentColor" strokeWidth={1.6} strokeLinecap="round" strokeLinejoin="round">
              <path d={ICONS[s.id] ?? DOT} />
            </svg>
            <span className={cn("max-w-full truncate text-[0.8rem] leading-tight", active && "font-semibold")}>{s.name}</span>
          </PageLink>
        );
      })}
    </nav>
  );
}
