export const SCREENS = [
  { id: "markets", name: "Markets", code: "MKT" },
  { id: "charts", name: "Charts", code: "CHART" },
  { id: "news", name: "News", code: "NEWS" },
  { id: "sentiment", name: "Sentiment", code: "SENT" },
  { id: "calendar", name: "Calendar", code: "CAL" },
  { id: "macro", name: "Macro", code: "MACRO" },
  { id: "predictions", name: "Predictions", code: "PRED" },
  { id: "signals", name: "Signals", code: "SIG" },
  { id: "paper", name: "Paper", code: "PAPER" },
  { id: "knowledge", name: "Knowledge", code: "KNOW", phase: 7, summary: "Your library, semantic search and the knowledge graph." },
  { id: "capture", name: "Capture", code: "CAP", phase: 7, summary: "Save articles, PDFs, files and X posts." },
  { id: "settings", name: "Settings", code: "SET" },
] as const;

export type Screen = (typeof SCREENS)[number];
export type ScreenId = Screen["id"];
