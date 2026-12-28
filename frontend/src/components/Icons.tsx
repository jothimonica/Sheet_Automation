const PATHS: Record<string, string> = {
  sheet: 'M5 3h10l4 4v14H5z M14 3v5h5 M8 12h8 M8 16h8 M11 12v4',
  link: 'M10 13a4 4 0 0 0 6 0l3-3a4 4 0 0 0-6-6l-2 2 M14 11a4 4 0 0 0-6 0l-3 3a4 4 0 0 0 6 6l2-2',
  upload: 'M12 16V4m-5 5 5-5 5 5 M4 15v5h16v-5',
  select: 'M4 5h16v14H4z M4 10h16 M10 10v9',
  spark: 'm12 2 2.5 7.5L22 12l-7.5 2.5L12 22l-2.5-7.5L2 12l7.5-2.5z',
  check: 'm5 12 4 4L19 6',
  arrow: 'M4 12h15m-6-6 6 6-6 6',
  lock: 'M6 10h12v11H6z M8 10V7a4 4 0 0 1 8 0v3 M12 14v3',
  shield: 'M12 2 4 5v6c0 5.25 3.4 9.74 8 11 4.6-1.26 8-5.75 8-11V5z',
  help: 'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0 M9 9a3 3 0 1 1 4 3c-1 1-1 1-1 2 M12 17h.01',
  globe: 'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0 M2 12h20 M12 2a17 17 0 0 1 0 20 17 17 0 0 1 0-20',
  download: 'M12 3v13m-5-5 5 5 5-5 M4 17v4h16v-4',
  trash: 'M3 6h18 M8 6V4h8v2 M19 6l-1 14H6L5 6',
}

export function Icon({ name, size = 20 }: { name: string; size?: number }) {
  return (
    <svg
      aria-hidden="true"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.65"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d={PATHS[name] ?? PATHS.check} />
    </svg>
  )
}

export function HeroArt() {
  return (
    <svg className="hidden w-48 shrink-0 lg:block" viewBox="0 0 190 150" fill="none" aria-hidden="true">
      <circle cx="104" cy="75" r="59" fill="#E5F2EB" />
      <circle cx="104" cy="75" r="70" stroke="#D5E8DF" strokeDasharray="3 5" />
      <g transform="rotate(-10 100 76)">
        <rect x="57" y="29" width="91" height="103" rx="10" fill="#D0E7DC" />
        <rect x="51" y="23" width="91" height="103" rx="10" fill="white" stroke="#A9CDBC" />
        <rect x="62" y="35" width="28" height="7" rx="3" fill="#256B5A" />
        <rect x="62" y="53" width="69" height="59" rx="4" fill="#F4FAF7" stroke="#C7DFD3" />
        <path d="M62 68h69M62 83h69M62 98h69M85 53v59m23-59v59" stroke="#C7DFD3" />
        <path d="M85 68h23v15H85z" fill="#A8D8C4" />
      </g>
      <rect x="124" y="87" width="43" height="36" rx="10" fill="#256B5A" />
      <path
        d="m136 105 6 6 12-13"
        stroke="white"
        strokeWidth="2.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path d="M35 43v14m-7-7h14m123-24v12m-6-6h12" stroke="#629885" strokeWidth="2" strokeLinecap="round" />
      <circle cx="34" cy="103" r="3" fill="#87B6A4" />
    </svg>
  )
}
