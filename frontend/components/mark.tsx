/** Three signals woven into one answer. */
export function Mark({ size = 22 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" strokeWidth="2.4" strokeLinecap="round" aria-hidden="true">
      <path d="M2.5 5C9.5 5 9 12 16 12" stroke="#22d8cc" />
      <path d="M2.5 12H16" stroke="#b9e53c" />
      <path d="M2.5 19C9.5 19 9 12 16 12" stroke="#b77cff" />
      <circle cx="18.6" cy="12" r="3.4" fill="#ffd21f" />
    </svg>
  );
}
