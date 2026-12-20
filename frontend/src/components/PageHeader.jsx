export default function PageHeader({ eyebrow, title, subtitle, action }) {
  return (
    <div className="page-head rise">
      <div>
        {eyebrow && <div className="eyebrow">{eyebrow}</div>}
        <h1>{title}</h1>
        {subtitle && <p>{subtitle}</p>}
      </div>
      {action && <div className="page-actions">{action}</div>}
    </div>
  )
}
