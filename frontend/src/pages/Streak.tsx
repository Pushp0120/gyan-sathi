import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Brain, CheckCircle2, Crown, Flame, Gift, Target } from 'lucide-react'
import { api } from '../services/api'
import type { ProgressData, StreakInfo } from '../types'
import FireAnimation from '../components/FireAnimation'

function guDate(iso: string | null) {
  if (!iso) return ''
  const d = new Date(iso)
  return isNaN(d.getTime())
    ? ''
    : d.toLocaleDateString('gu-IN', { day: 'numeric', month: 'long', year: 'numeric' })
}

export default function Streak() {
  const [data, setData] = useState<ProgressData | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    api<ProgressData>('/api/progress')
      .then(setData)
      .catch(() => {})
      .finally(() => setLoading(false))
  }, [])

  const streak: StreakInfo | undefined = data?.streak
  const required = Math.max(1, streak?.required_days ?? 30)
  const minQuestions = Math.max(1, streak?.min_questions ?? 10)
  const done = Math.max(0, Math.min(streak?.current_streak ?? 0, required))
  const pct = Math.round((done / required) * 100)
  const creditedToday = !!streak?.credited_today
  const reward = streak?.reward
  const left = Math.max(0, required - done)

  return (
    <div className="max-w-3xl mx-auto px-4 py-6 space-y-5">
      <div className="flex items-center gap-2">
        <Flame className="text-brand-orange" size={22} />
        <h1 className="text-lg font-bold text-navy-900">સ્ટ્રીક</h1>
      </div>

      {/* Hero */}
      <section className="bg-gradient-to-br from-navy-900 via-navy-800 to-brand-blue rounded-2xl p-5 text-white shadow-card">
        <div className="flex items-center gap-4">
          <div className="shrink-0 -my-3">
            <FireAnimation size={96} />
          </div>
          <div className="flex-1 min-w-0">
            <div className="text-3xl font-extrabold leading-none">
              {done}
              <span className="text-base font-semibold text-white/70">/{required} દિવસ</span>
            </div>
            <p className="text-xs text-white/80 mt-1.5">
              {creditedToday
                ? 'આજનું ક્વિઝ પૂર્ણ ✅ સ્ટ્રીક ચાલુ છે!'
                : `આજે ${minQuestions} પ્રશ્નનું ક્વિઝ પૂર્ણ કરો`}
            </p>
            <div className="mt-2.5 h-2 rounded-full bg-white/20 overflow-hidden">
              <div
                className="h-full rounded-full bg-brand-orange transition-all"
                style={{ width: `${pct}%` }}
              />
            </div>
          </div>
        </div>

        <Link
          to="/quiz?count=10"
          className="mt-4 w-full flex items-center justify-center gap-2 rounded-xl bg-brand-orange py-2.5 text-sm font-bold text-white hover:bg-brand-orange-dark"
        >
          <Brain size={16} /> આજનું ક્વિઝ રમો
        </Link>
      </section>

      {/* 30-day track */}
      <section className="bg-white rounded-2xl shadow-card p-5">
        <div className="flex items-center justify-between mb-3">
          <h2 className="font-bold text-navy-900">તમારો {required} દિવસનો રસ્તો</h2>
          <span className="text-xs font-semibold text-brand-orange">
            {left === 0 ? 'પૂર્ણ 🎉' : `${left} દિવસ બાકી`}
          </span>
        </div>
        <div className="grid grid-cols-10 gap-1.5">
          {Array.from({ length: required }, (_, i) => {
            const day = i + 1
            const isDone = day <= done
            const isToday = day === (creditedToday ? done : done + 1)
            return (
              <div
                key={day}
                className={`aspect-square flex items-center justify-center rounded-lg text-[11px] font-bold ${
                  isDone
                    ? 'bg-brand-orange text-white'
                    : isToday
                    ? 'bg-amber-50 text-brand-orange border-2 border-brand-orange'
                    : 'bg-navy-50 text-navy-300'
                }`}
                title={`દિવસ ${day}`}
              >
                {isDone ? '🔥' : day}
              </div>
            )
          })}
        </div>
        {loading && <p className="mt-3 text-xs text-navy-400">લોડ થઈ રહ્યું છે…</p>}
      </section>

      {/* Reward status */}
      <section className="bg-white rounded-2xl shadow-card p-5">
        <h2 className="flex items-center gap-2 font-bold text-navy-900 mb-2">
          <Gift size={18} className="text-brand-orange" /> મફત Premium ઇનામ
        </h2>
        {reward?.granted_today ? (
          <div className="rounded-xl bg-amber-50 border border-amber-200 p-3 text-sm text-navy-900">
            <div className="flex items-center gap-1.5 font-bold">
              <Crown size={16} className="text-brand-orange" /> {reward.days} દિવસનું મફત Premium મળ્યું 🎉
            </div>
            <div className="text-xs text-navy-600 mt-0.5">
              Premium સમાપ્તિ: {guDate(reward.expires_on)}
            </div>
          </div>
        ) : reward?.active ? (
          <div className="rounded-xl bg-emerald-50 border border-emerald-200 p-3 text-sm text-navy-900">
            <div className="flex items-center gap-1.5 font-bold">
              <CheckCircle2 size={16} className="text-brand-green" /> મફત Premium સક્રિય છે
            </div>
            <div className="text-xs text-navy-600 mt-0.5">
              સમાપ્તિ: {guDate(reward.expires_on)}
            </div>
          </div>
        ) : (
          <p className="text-sm text-navy-600">
            {required} દિવસ સતત ક્વિઝ રમો — પછી {reward?.days ?? required} દિવસનું Premium મફત મળશે.
          </p>
        )}
        {streak?.premium_until && !reward?.granted_today && (
          <p className="mt-2 text-[11px] text-navy-400">
            તમારું Premium ચાલુ છે: {guDate(streak.premium_until)} સુધી
          </p>
        )}
      </section>

      {/* Rules */}
      <section className="bg-white rounded-2xl shadow-card p-5">
        <h2 className="flex items-center gap-2 font-bold text-navy-900 mb-3">
          <Target size={18} className="text-brand-blue" /> નિયમો
        </h2>
        <ul className="space-y-2 text-sm text-navy-700">
          <li className="flex gap-2">
            <span className="text-brand-orange font-bold">1.</span>
            દરરોજ ઓછામાં ઓછા {minQuestions} પ્રશ્નોનું ક્વિઝ પૂર્ણ કરો.
          </li>
          <li className="flex gap-2">
            <span className="text-brand-orange font-bold">2.</span>
            એક દિવસમાં એક જ વાર સ્ટ્રીક ગણાય છે.
          </li>
          <li className="flex gap-2">
            <span className="text-brand-orange font-bold">3.</span>
            વચ્ચે એક દિવસ ચૂકી જાઓ તો સ્ટ્રીક ફરી શરૂ થાય છે.
          </li>
          <li className="flex gap-2">
            <span className="text-brand-orange font-bold">4.</span>
            {required} દિવસ પૂરા થતાં જ Premium મફત મળે છે.
          </li>
        </ul>
      </section>
    </div>
  )
}
