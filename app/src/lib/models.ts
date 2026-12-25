/** "gemini-3.5-flash-lite" as people write it: "Gemini 3.5 Flash-Lite". Also "a and b" of a report. */
export function modelName(id: string): string {
  return id
    .split(" and ")
    .map((one) =>
      one
        .replace(/-(preview|free|it)$/, "")
        .replace("flash-lite", "flash_lite")
        .split("-")
        .map((word) => word.split("_").map((w) => (/^\d+b$/.test(w) ? w.toUpperCase() : w.charAt(0).toUpperCase() + w.slice(1))).join("-"))
        .join(" "),
    )
    .join(" and ");
}
