import { useState } from 'react'

export default function Snow() {
  const [paused, setPaused] = useState(() => {
    try { return localStorage.getItem('hw-snow') === 'off' }
    catch { return false }
  })

  function toggle() {
    setPaused(!paused)
    try { localStorage.setItem('hw-snow', paused ? 'on' : 'off') }
    catch { /* Keep the preference for this page if storage is disabled. */ }
  }

  return (
    <>
      <div className="snow" aria-hidden="true" hidden={paused}>
        {Array.from({ length: 46 }, (_, i) => (
          <i key={i} style={{
            left: (i * 37.3) % 100 + '%',
            animationDuration: 15 + (i * 7) % 19 + 's',
            animationDelay: -(i * 11.73 % 31) + 's',
            fontSize: 9 + (i * 3) % 14 + 'px',
          }} />
        ))}
      </div>
      <button type="button" className="snow-switch" onClick={toggle} aria-pressed={!paused}>
        <i aria-hidden="true" /> {paused ? 'Show snow' : 'Hide snow'}
      </button>
    </>
  )
}
