import { Link } from 'react-router-dom'

/** KnowledgeHub mark: a citation bracket around a highlighted passage. */
export function BrandMark({ size = 22 }) {
  return (
    <svg viewBox="0 0 24 24" width={size} height={size} aria-hidden="true">
      <path className="bracket" d="M8 4.5H5v15h3" fill="none" stroke="#fff" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round" />
      <path className="bracket" d="M16 4.5h3v15h-3" fill="none" stroke="#fff" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round" />
      <rect x="8.6" y="9.6" width="6.8" height="4.8" rx="1.4" fill="#FFC83D" />
    </svg>
  )
}

export default function Brand({ dark = false, to = '/', compact = false }) {
  return (
    <Link to={to} className={`brand ${dark ? 'on-dark' : ''}`} aria-label="KnowledgeHub home">
      <span className="brand-mark"><BrandMark /></span>
      {!compact && <span className="brand-word"><b>Knowledge</b><span>Hub</span></span>}
    </Link>
  )
}
