import Link from "next/link";

export function Brand() {
  return (
    <Link className="brand" href="/" aria-label="LabLock home">
      <svg aria-hidden="true" viewBox="0 0 40 40" width="34" height="34" fill="none">
        <path d="M5 10 20 3l15 7v20l-15 7-15-7V10Z" stroke="currentColor" strokeWidth="2.3" />
        <path d="M9 13l11 5 11-5M20 18v14" stroke="currentColor" strokeWidth="1.5" />
        <path d="M15 23v-3a5 5 0 0 1 10 0v3" stroke="#121518" strokeWidth="4" />
        <path d="M15 23v-3a5 5 0 0 1 10 0v3" stroke="currentColor" strokeWidth="1.7" />
        <rect x="13" y="22" width="14" height="9" rx="2" fill="currentColor" />
        <path d="M20 25v3" stroke="#121518" strokeWidth="1.7" strokeLinecap="round" />
      </svg>
      <span>Lab<span>Lock</span></span>
    </Link>
  );
}
