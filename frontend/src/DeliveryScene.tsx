import { useEffect, useRef, useState } from 'react'

const truckImage = import.meta.env.BASE_URL + 'truck.png'
const poster = import.meta.env.BASE_URL + 'delivery-loop-poster.webp'
type Playback = ReturnType<typeof import('./deliveryAnimation').createDeliveryAnimation>

export function TruckIcon() {
  return <span className="winter-truck" aria-hidden="true"><img className="brand-mark" src={truckImage} alt="" width="42" height="28" /></span>
}

export default function DeliveryScene() {
  const canvas = useRef<HTMLCanvasElement>(null)
  const playback = useRef<Playback | null>(null)
  const [paused, setPaused] = useState(false)
  const [ready, setReady] = useState(false)

  useEffect(() => {
    const element = canvas.current
    if (!element) return
    let disposed = false
    import('./deliveryAnimation').then(({ createDeliveryAnimation }) => {
      if (!disposed) playback.current = createDeliveryAnimation(element, setReady)
    }).catch(() => {
      if (!disposed) setReady(false)
    })
    return () => {
      disposed = true
      playback.current?.dispose()
      playback.current = null
    }
  }, [])

  function togglePlayback() {
    playback.current?.setPaused(!paused)
    setPaused(!paused)
  }

  return (
    <div className="delivery-scene" data-ready={ready}>
      <div className="scene-view" role="img" aria-label="A blue delivery truck driving around a curved road in a snowy landscape">
        <canvas ref={canvas} aria-hidden="true" />
        {!ready && <img className="scene-poster" src={poster} alt="" />}
      </div>
      {ready && (
        <button className="scene-playback" type="button" onClick={togglePlayback}>
          {paused ? 'Play animation' : 'Pause animation'}
        </button>
      )}
    </div>
  )
}
