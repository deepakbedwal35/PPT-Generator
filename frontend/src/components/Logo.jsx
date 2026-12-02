export default function Logo({ className = 'h-6 w-6' }) {
  return (
    <svg className={className} viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="6" fill="#1f6b4f" />
      <rect x="6" y="8" width="20" height="13" rx="1.5" fill="none" stroke="#fff" strokeWidth="2" />
      <path d="M10 13h12M10 16.5h8M16 21v4M11 25h10" stroke="#fff" strokeWidth="2" strokeLinecap="round" />
    </svg>
  );
}
