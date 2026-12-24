export const SCREENS = [
  { id: "markets", name: "Markets", code: "MKT" },
  { id: "news", name: "News", code: "NEWS", phase: 3, summary: "Live news wire with instrument and source filters, and sentiment." },
  { id: "calendar", name: "Calendar", code: "CAL", phase: 4, summary: "The week's economic events, a countdown to the next one, and surprises." },
  { id: "macro", name: "Macro", code: "MACRO", phase: 4, summary: "Indicator charts, FedWatch, the impact matrix and a correlation heatmap." },
  { id: "knowledge", name: "Knowledge", code: "KNOW", phase: 5, summary: "Your library, semantic search and the knowledge graph." },
  { id: "capture", name: "Capture", code: "CAP", phase: 5, summary: "Save articles, PDFs, files and X posts." },
  { id: "settings", name: "Settings", code: "SET" },
] as const;

export type Screen = (typeof SCREENS)[number];
export type ScreenId = Screen["id"];
