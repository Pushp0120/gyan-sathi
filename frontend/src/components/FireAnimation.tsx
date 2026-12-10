import { useEffect, useState } from 'react'
import Lottie from 'lottie-react'
import { Flame } from 'lucide-react'

/**
 * Fire Lottie animation (Noto fire emoji), used for streak feedback.
 * The animation file is loaded once and cached for the session.
 */
const FIRE_URL = 'https://fonts.gstatic.com/s/e/notoemoji/latest/1f525/lottie.json'
let cached: object | null = null

export default function FireAnimation({
  size = 120,
  loop = true,
  className = '',
}: {
  size?: number
  loop?: boolean
  className?: string
}) {
  const [data, setData] = useState<object | null>(cached)

  useEffect(() => {
    if (cached) return
    let alive = true
    fetch(FIRE_URL)
      .then((r) => (r.ok ? r.json() : null))
      .then((json) => {
        if (json && alive) {
          cached = json
          setData(json)
        }
      })
      .catch(() => {})
    return () => {
      alive = false
    }
  }, [])

  return (
    <div className={className} style={{ width: size, height: size }} aria-hidden="true">
      {data ? (
        <Lottie
          animationData={data}
          loop={loop}
          autoplay
          style={{ width: '100%', height: '100%' }}
        />
      ) : (
        <div className="w-full h-full flex items-center justify-center">
          <Flame size={Math.round(size * 0.8)} className="text-brand-orange" />
        </div>
      )}
    </div>
  )
}
