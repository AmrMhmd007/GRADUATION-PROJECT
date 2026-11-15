// Stroke icons (24x24, currentColor). Hand-drawn paths; no third-party icon set.
const P = {
  home: "M4 11.5 12 4l8 7.5M6 10v9h12v-9M10 19v-5h4v5",
  grid: "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z",
  shield: "M12 3.5 5 6v5.5c0 4.5 3 7.6 7 9 4-1.4 7-4.5 7-9V6l-7-2.5ZM9.3 12.2l1.9 1.9 3.5-3.9",
  building: "M5 21V6l7-3 7 3v15M9 21v-6h6v6M9 10h.01M12 10h.01M15 10h.01",
  cap: "M2.5 9 12 4.5 21.5 9 12 13.5 2.5 9ZM6.5 11v4.2c0 1.6 2.5 3.3 5.5 3.3s5.5-1.7 5.5-3.3V11",
  radio: "M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6ZM5.6 5.6a9 9 0 0 0 0 12.8M18.4 5.6a9 9 0 0 1 0 12.8M8.5 8.5a5 5 0 0 0 0 7M15.5 8.5a5 5 0 0 1 0 7",
  bolt: "M13 3 5 13h6l-1 8 8-10h-6l1-8Z",
  bell: "M6 16V11a6 6 0 1 1 12 0v5l1.5 2h-15L6 16ZM10 20a2 2 0 0 0 4 0",
  search: "M11 4a7 7 0 1 0 4.2 12.6l4.1 4.1 1.4-1.4-4.1-4.1A7 7 0 0 0 11 4Z",
  sun: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8ZM12 2v2M12 20v2M4.2 4.2l1.4 1.4M18.4 18.4l1.4 1.4M2 12h2M20 12h2M4.2 19.8l1.4-1.4M18.4 5.6l1.4-1.4",
  moon: "M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5Z",
  user: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM4 20c0-3.3 3.6-5 8-5s8 1.7 8 5",
  users: "M9 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM3 19c0-3 2.7-5 6-5s6 2 6 5M17 11a2.5 2.5 0 1 0 0-5M18 14.2c1.8.6 3 2 3 4.8",
  logout: "M9 4H5v16h4M16 8l4 4-4 4M20 12H9",
  chevron: "m9 6 6 6-6 6",
  chevronDown: "m6 9 6 6 6-6",
  menu: "M4 6h16M4 12h16M4 18h16",
  close: "m6 6 12 12M18 6 6 18",
  alert: "M12 4 2.5 20h19L12 4ZM12 10v4M12 17.2v.1",
  check: "m5 12.5 4.5 4.5L19 7.5",
  info: "M12 11v6M12 7.5v.1M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18Z",
  cpu: "M8 8h8v8H8V8ZM5 11H3M5 13H3M21 11h-2M21 13h-2M11 5V3M13 5V3M11 21v-2M13 21v-2",
  map: "m3 6 6-2 6 2 6-2v14l-6 2-6-2-6 2V6ZM9 4v14M15 6v14",
  gear: "M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6ZM12 3l1.2 2.4 2.6.6 2-1.7 1.7 1.7-1.7 2 .6 2.6L21 12l-2.4 1.2-.6 2.6 1.7 2-1.7 1.7-2-1.7-2.6.6L12 21l-1.2-2.4-2.6-.6-2 1.7-1.7-1.7 1.7-2-.6-2.6L3 12l2.4-1.2.6-2.6-1.7-2 1.7-1.7 2 1.7 2.6-.6L12 3Z",
  activity: "M3 12h4l3-8 4 16 3-8h4",
  door: "M6 21V4h9l3 2v15M6 21h14M13 12.5v.1",
  layers: "m12 3 9 5-9 5-9-5 9-5ZM4.8 11.6 12 15.6l7.2-4M4.8 15.6 12 19.6l7.2-4",
  panelLeft: "M4 5h16v14H4V5ZM9 5v14",
  external: "M14 4h6v6M20 4l-9 9M10 6H5v13h13v-5",
};

export default function Icon({ name, size = 16, className, title }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
      strokeLinecap="round" strokeLinejoin="round" className={className} role={title ? "img" : undefined}
      aria-hidden={title ? undefined : "true"} aria-label={title} focusable="false" style={{ flexShrink: 0 }}>
      <path d={P[name] || P.info} />
    </svg>
  );
}
