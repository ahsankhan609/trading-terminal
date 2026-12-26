/** A drawn background: two quiet price lines under a soft light. Its shapes are always the same. */

const [WIDE, HIGH] = [1600, 900];
const STEPS = 64;

/** Such a line as a price makes. The same seed gives the same line. */
function line(seed: number, from: number, to: number, swing: number) {
  let state = seed;
  const random = () => (state = (state * 48271) % 2147483647) / 2147483647;
  let drift = 0;
  return Array.from({ length: STEPS + 1 }, (_, n) => {
    drift = drift * 0.6 + (random() - 0.5) * swing;
    return [(n / STEPS) * WIDE, from + ((to - from) * n) / STEPS + drift] as const;
  });
}

const path = (points: ReturnType<typeof line>) => points.map(([x, y], n) => `${n ? "L" : "M"}${x.toFixed(0)} ${y.toFixed(0)}`).join("");
const area = (points: ReturnType<typeof line>) => `${path(points)}V${HIGH}H0Z`;

const FAR = line(7, 830, 500, 80);
const NEAR = line(41, 890, 710, 60);
const CANDLES = FAR.filter((_, n) => n % 3 === 1).map(([x, y], n) => ({ x, y: y - 46 - ((n * 37) % 30), body: 18 + ((n * 53) % 34), up: (n * 7) % 5 < 3 }));

export function Backdrop() {
  return (
    <svg viewBox={`0 0 ${WIDE} ${HIGH}`} preserveAspectRatio="xMidYMid slice" aria-hidden className="drift absolute inset-0 h-full w-full">
      <defs>
        <radialGradient id="light" cx="0.5" cy="0" r="0.8">
          <stop offset="0" stopColor="var(--accent-hue)" stopOpacity="0.16" />
          <stop offset="1" stopColor="var(--accent-hue)" stopOpacity="0" />
        </radialGradient>
        {/* The lines fade out in the middle, where the words are. */}
        <radialGradient id="hush">
          <stop offset="0.65" stopColor="black" />
          <stop offset="1" stopColor="black" stopOpacity="0" />
        </radialGradient>
        <mask id="quiet" maskUnits="userSpaceOnUse" x={0} y={0} width={WIDE} height={HIGH}>
          <rect width={WIDE} height={HIGH} fill="white" />
          <ellipse cx={WIDE / 2} cy={HIGH / 2 + 20} rx={780} ry={440} fill="url(#hush)" />
        </mask>
        <linearGradient id="far" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0.4" stopColor="var(--accent-hue)" stopOpacity="0.10" />
          <stop offset="1" stopColor="var(--accent-hue)" stopOpacity="0" />
        </linearGradient>
      </defs>
      <rect width={WIDE} height={HIGH} fill="url(#light)" />
      {[180, 360, 540, 720].map((y) => (
        <line key={y} x1={0} x2={WIDE} y1={y} y2={y} className="stroke-grid" />
      ))}
      <g mask="url(#quiet)">
        <g className="opacity-20">
          {CANDLES.map(({ x, y, body, up }) => (
            <g key={x} className={up ? "fill-positive stroke-positive" : "fill-destructive stroke-destructive"}>
              <line x1={x} x2={x} y1={y - body} y2={y + body} strokeWidth={2} />
              <rect x={x - 5} y={y - body / 2} width={10} height={body} rx={2} />
            </g>
          ))}
        </g>
        <path d={area(FAR)} fill="url(#far)" />
        <path d={path(FAR)} fill="none" strokeWidth={2} strokeLinejoin="round" className="stroke-primary opacity-40" />
        <path d={area(NEAR)} className="fill-background opacity-70" />
        <path d={path(NEAR)} fill="none" strokeWidth={1.5} strokeLinejoin="round" className="stroke-second opacity-25" />
      </g>
    </svg>
  );
}
