import type { ComponentProps, MouseEvent } from "react";
import { cn } from "@/lib/utils";

type Props = Omit<ComponentProps<"a">, "href" | "onClick"> & {
  /** The address of the page, for a new tab or window. */
  to: string;
  /** Shows the page here, after a plain click. */
  onOpen: () => void;
  /** The whole table row is the link. The row needs `relative`, and its other links and buttons `relative z-10`. */
  row?: boolean;
};

/** Opens a page of the app. It is a real link, so the browser can open it in a new tab or window too:
 *  with a right click, the middle button of the mouse, or Ctrl or Shift and a click. */
export function PageLink({ to, onOpen, row = false, className, ...props }: Props) {
  const click = (event: MouseEvent) => {
    event.stopPropagation(); // a row that is clicked opens a page too
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    onOpen();
  };
  return <a href={to} onClick={click} className={cn(row && "after:absolute after:inset-0", className)} {...props} />;
}
