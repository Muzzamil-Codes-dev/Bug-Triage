/** The small mascot. Always decorative: the words next to it carry the meaning. */
export default function Ladybird({ className = "", style }) {
  return (
    <svg
      className={`ladybird ${className}`}
      style={style}
      viewBox="0 0 48 32"
      aria-hidden="true"
      focusable="false"
    >
      <g className="ladybird-legs">
        <path d="M14 26v4M23 26v4M32 26v4M39 13c1-4 3-5 5-5" />
      </g>
      <path className="ladybird-dark" d="M33 26a8.5 8.5 0 0 0 0-15z" />
      <path className="ladybird-shell" d="M4 26a16 16 0 0 1 32 0z" />
      <g className="ladybird-dark">
        <circle cx="14" cy="20" r="2.6" />
        <circle cx="22" cy="15.5" r="2.6" />
        <circle cx="27" cy="22" r="2.6" />
      </g>
    </svg>
  );
}
