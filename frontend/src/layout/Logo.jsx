export function Logo() {
  return (
    <span className="logo">
      <svg width="28" height="28" viewBox="0 0 32 32" aria-hidden="true">
        <rect width="32" height="32" rx="8" fill="var(--accent)" />
        <path d="M9 22 16 9l7 13" fill="none" stroke="#fff" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
        <path d="M11.5 18h9" stroke="#fff" strokeWidth="3" strokeLinecap="round" />
      </svg>
      <span className="logo-text">Alignly</span>
    </span>
  );
}
