import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { ChartWindow } from "./screens/ChartWindow";
import "./index.css";

const charts = new URLSearchParams(location.search).has("charts");

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {charts ? <ChartWindow /> : <App />}
  </StrictMode>,
);
