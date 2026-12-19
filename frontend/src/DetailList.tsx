import type { ReactNode } from 'react'

type Detail = { label: string; value: ReactNode }

export default function DetailList({ items, wide = false }: { items: Detail[]; wide?: boolean }) {
  return (
    <dl className={wide ? 'detail-list detail-grid' : 'detail-list'}>
      {items.map(({ label, value }) => (
        <div className="detail-pair" key={label}>
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  )
}
