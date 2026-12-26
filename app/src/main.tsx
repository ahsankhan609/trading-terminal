import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { pageOf } from "./lib/address";
import { api, BackendUnreachable } from "./lib/api";
import { startChoices } from "./lib/choices";
import { startLook } from "./lib/look";
import { ChartWindow } from "./screens/ChartWindow";
import { InstrumentWindow } from "./screens/InstrumentWindow";
import { NewsWindow } from "./screens/NewsWindow";
import "./index.css";

/** Errors of the pages go into the log. The same one is sent only once, and at most 20. */
const sent = new Set<string>();
function note(error: unknown) {
  const message = error instanceof Error ? `${error.name}: ${error.message}` : String(error);
  if (error instanceof BackendUnreachable || sent.has(message) || sent.size >= 20) return;
  sent.add(message);
  api.noteError(message.slice(0, 2000), (error instanceof Error && error.stack ? error.stack : "").slice(0, 8000)).catch(() => undefined);
}
window.addEventListener("error", (event) => note(event.error ?? event.message));
window.addEventListener("unhandledrejection", (event) => note(event.reason));

startLook();
const page = pageOf(location);

await startChoices();
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {page.kind === "chart" ? <ChartWindow symbol={page.symbol} />
      : page.kind === "news" ? <NewsWindow asked={page.asked} />
      : page.kind === "instrument" ? <InstrumentWindow which={page.which} />
      : <App first={page} />}
  </StrictMode>,
);
