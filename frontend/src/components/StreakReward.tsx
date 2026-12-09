import { Flame, Gift } from 'lucide-react'
import type { StreakInfo } from '../types'

function guDate(iso: string | null) {
  if (!iso) return ''
  const d = new Date(iso)
  return isNaN(d.getTime())
    ? ''
    : d.toLocaleDateString('gu-IN', { day: 'numeric', month: 'long', year: 'numeric' })
}

/**
 * Streak status block. Renders nothing unless the server has the feature on,
 * so the pages look exactly as before while STREAK_REWARD_ENABLED is false.
 */
export default function StreakReward({
  streak,
  compact = false,
}: {
  streak?: StreakInfo | null
  compact?: boolean
}) {
  if (!streak?.enabled) return null

  const required = Math.max(1, streak.required_days)
  const day = Math.max(0, Math.min(streak.current_streak, required))
  const pct = Math.round((day / required) * 100)
  const statusText = streak.credited_today
    ? 'આજનું ક્વિઝ પૂર્ણ ✅'
    : `આજે ${streak.min_questions} પ્રશ્નનું ક્વિઝ પૂર્ણ કરો`
  const reward = streak.reward
  const rewardToday = !!reward?.granted_today

  return (
    <div className={compact ? 'mt-3 rounded-xl bg-white/10 px-3 py-2.5' : 'bg-white rounded-2xl shadow-card p-5'}>
      <div className="flex items-center justify-between gap-2">
        <div className={`flex items-center gap-1.5 text-sm font-bold ${compact ? 'text-white' : 'text-navy-900'}`}>
          <Flame size={16} className="text-brand-orange" />
          Day {day}/{required}
        </div>
        <div
          className={`text-[11px] font-semibold ${
            compact ? 'text-white/85' : streak.credited_today ? 'text-brand-green' : 'text-navy-500'
          }`}
        >
          {statusText}
        </div>
      </div>

      <div className={`mt-2 h-2 rounded-full overflow-hidden ${compact ? 'bg-white/20' : 'bg-navy-100'}`}>
        <div
          className="h-full rounded-full bg-brand-orange transition-all"
          style={{ width: `${pct}%` }}
        />
      </div>

      {rewardToday && reward ? (
        <div
          className={`mt-3 rounded-xl px-3 py-2.5 ${
            compact ? 'bg-white/15 text-white' : 'bg-amber-50 border border-amber-200 text-navy-900'
          }`}
        >
          <div className="flex items-center gap-1.5 text-sm font-bold">
            <Gift size={15} className="text-brand-orange" />
            {reward.days} દિવસનું મફત Premium મળ્યું 🎉
          </div>
          <div className={`text-xs mt-0.5 ${compact ? 'text-white/85' : 'text-navy-600'}`}>
            Premium સમાપ્તિ: {guDate(reward.expires_on)}
          </div>
        </div>
      ) : reward?.active ? (
        <div className={`mt-2 text-[11px] ${compact ? 'text-white/85' : 'text-navy-500'}`}>
          🎁 મફત Premium — સમાપ્તિ: {guDate(reward.expires_on)}
        </div>
      ) : null}
    </div>
  )
}
