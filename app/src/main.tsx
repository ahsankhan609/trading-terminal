import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { ChartWindow } from "./screens/ChartWindow";
import { NewsWindow } from "./screens/NewsWindow";
import "./index.css";

const page = new URLSearchParams(location.search);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {page.has("charts") ? <ChartWindow /> : page.has("news") ? <NewsWindow /> : <App />}
  </StrictMode>,
);
