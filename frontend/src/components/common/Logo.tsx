// A lidded bin: green lid (things), blue box (places).
const Logo = () => (
  <span className="inline-flex items-center gap-2.5">
    <svg viewBox="0 0 20 16" className="h-4 w-5 flex-none" aria-hidden>
      <path d="M0 0h20v5H0z" className="fill-green" />
      <path d="M2 7h16v8H2z" fill="none" strokeWidth="2" className="stroke-blue" />
    </svg>
    <span className="text-title font-normal">binventory</span>
  </span>
);

export default Logo;
