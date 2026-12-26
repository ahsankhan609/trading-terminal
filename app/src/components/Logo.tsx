/** The candles of the app's icon, in the accent colour. */
export function Logo({ className }: { className?: string }) {
  return (
    <svg viewBox="196 160 638 660" aria-hidden className={className}>
      <path
        className="fill-primary"
        d="M262 250h28v180h56v280h-56v100h-28v-100h-56v-280h56zM498 170h28v80h56v300h-56v140h-28v-140h-56v-300h56zM734 330h28v74h62v312h-62v114h-28v-114h-62v-312h62zM700 432v256h96v-256z"
        fillRule="evenodd"
      />
    </svg>
  );
}
