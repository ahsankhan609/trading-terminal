import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { ChartWindow } from "./screens/ChartWindow";
import "./index.css";

const chart = new URLSearchParams(location.search).get("chart");

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {chart ? <ChartWindow symbol={chart} /> : <App />}
  </StrictMode>,
);
