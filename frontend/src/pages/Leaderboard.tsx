import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Brain, CalendarDays, Gem, Medal, Trophy } from 'lucide-react'
import { api } from '../services/api'
import type { LeaderboardData, LeaderboardEntry } from '../types'

const medalStyle: Record<string, { ring: string; text: string; label: string }> = {
  diamond: { ring: 'ring-2 ring-cyan-400 bg-cyan-50', text: 'text-cyan-600', label: 'ડાયમંડ' },
  gold: { ring: 'ring-2 ring-amber-400 bg-amber-50', text: 'text-amber-500', label: 'ગોલ્ડ' },
  silver: { ring: 'ring-2 ring-slate-300 bg-slate-50', text: 'text-slate-400', label: 'સિલ્વર' },
}

function guRange(start: string, end: string) {
  const fmt = (s: string) => {
    const d = new Date(`${s}T00:00:00`)
    return isNaN(d.getTime())
      ? ''
      : d.toLocaleDateString('gu-IN', { day: 'numeric', month: 'short' })
  }
  return `${fmt(start)} – ${fmt(end)}`
}

function Badge({ rank, size = 22 }: { rank: number; size?: number }) {
  if (rank === 1) return <Gem size={size} className="text-cyan-500" />
  if (rank === 2) return <Medal size={size} className="text-amber-500" />
  if (rank === 3) return <Medal size={size} className="text-slate-400" />
  return <span className="text-xs font-bold text-navy-400">{rank}</span>
}

function Row({ entry, me }: { entry: LeaderboardEntry; me: boolean }) {
  const style = entry.medal ? medalStyle[entry.medal] : null
  return (
    <div
      className={`flex items-center gap-3 rounded-xl px-3 py-2.5 ${
        me ? 'bg-navy-50 border border-navy-200' : 'bg-white'
      }`}
    >
      <div
        className={`w-9 h-9 shrink-0 flex items-center justify-center rounded-full bg-navy-50 ${
          style ? style.ring : ''
        }`}
      >
        <Badge rank={entry.rank} size={20} />
      </div>
      <div className="flex-1 min-w-0">
        <div className="text-sm font-semibold text-navy-900 truncate">
          {entry.name}
          {me && <span className="ml-1.5 text-[10px] font-bold text-brand-blue">તમે</span>}
        </div>
        <div className="text-[11px] text-navy-400">
          {entry.quizzes} ક્વિઝ · {entry.accuracy}% સચોટ
        </div>
      </div>
      <div className="text-right shrink-0">
        <div className="text-sm font-extrabold text-navy-900">{entry.points}</div>
        <div className="text-[10px] text-navy-400">પોઈન્ટ</div>
      </div>
    </div>
  )
}

export default function Leaderboard() {
  const [data, setData] = useState<LeaderboardData | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    api<LeaderboardData>('/api/leaderboard')
      .then(setData)
      .catch(() => {})
      .finally(() => setLoading(false))
  }, [])

  const top = data?.top ?? []
  const podium = top.slice(0, 3)
  const rest = top.slice(3)
  const me = data?.me
  const meOutside = !!me && me.rank > 10

  return (
    <div className="max-w-3xl mx-auto px-4 py-6 space-y-5">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Trophy className="text-brand-orange" size={22} />
          <h1 className="text-lg font-bold text-navy-900">સાપ્તાહિક લીડરબોર્ડ</h1>
        </div>
        {data && (
          <span className="flex items-center gap-1 text-[11px] font-semibold text-navy-400">
            <CalendarDays size={13} />
            {guRange(data.week_start, data.week_end)}
          </span>
        )}
      </div>

      {/* Top 3 */}
      <section className="bg-gradient-to-br from-navy-900 via-navy-800 to-brand-blue rounded-2xl p-5 text-white shadow-card">
        <p className="text-xs text-white/70">
          10 પ્રશ્નની ક્વિઝમાં આ અઠવાડિયે સૌથી વધુ સાચા જવાબ આપનારા વિદ્યાર્થીઓ
          {data?.standard ? ` · ધોરણ ${data.standard}` : ''}
        </p>
        {podium.length === 0 ? (
          <p className="mt-3 text-sm text-white/85">
            {loading ? 'લોડ થઈ રહ્યું છે…' : 'આ અઠવાડિયે હજી કોઈ ક્વિઝ રમ્યું નથી. પ્રથમ બનો!'}
          </p>
        ) : (
          <div className="mt-4 space-y-2">
            {podium.map((entry) => {
              const style = medalStyle[entry.medal || '']
              return (
                <div
                  key={entry.student_id}
                  className="flex items-center gap-3 rounded-xl bg-white/10 px-3 py-2.5"
                >
                  <div className={`w-9 h-9 shrink-0 flex items-center justify-center rounded-full ${style?.ring ?? ''} bg-white/90`}>
                    <Badge rank={entry.rank} size={20} />
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="text-sm font-bold truncate">{entry.name}</div>
                    <div className="text-[11px] text-white/70">
                      {style?.label} · {entry.quizzes} ક્વિઝ · {entry.accuracy}%
                    </div>
                  </div>
                  <div className="text-right shrink-0">
                    <div className="text-base font-extrabold">{entry.points}</div>
                    <div className="text-[10px] text-white/60">પોઈન્ટ</div>
                  </div>
                </div>
              )
            })}
          </div>
        )}
        <Link
          to="/quiz"
          className="mt-4 w-full flex items-center justify-center gap-2 rounded-xl bg-brand-orange py-2.5 text-sm font-bold text-white hover:bg-brand-orange-dark"
        >
          <Brain size={16} /> ક્વિઝ રમીને પોઈન્ટ મેળવો
        </Link>
      </section>

      {/* Ranks 4-10 */}
      {rest.length > 0 && (
        <section className="bg-white rounded-2xl shadow-card p-3 space-y-1.5">
          <h2 className="px-2 pt-1 pb-1 text-sm font-bold text-navy-900">ટોપ 10</h2>
          {rest.map((entry) => (
            <Row key={entry.student_id} entry={entry} me={entry.student_id === me?.student_id} />
          ))}
        </section>
      )}

      {/* Your rank when outside top 10 */}
      {meOutside && (
        <section className="bg-white rounded-2xl shadow-card p-3">
          <h2 className="px-2 pt-1 pb-2 text-sm font-bold text-navy-900">તમારો ક્રમ</h2>
          <Row entry={me!} me />
        </section>
      )}

      {!me && !loading && top.length > 0 && (
        <p className="text-xs text-center text-navy-400">
          આ અઠવાડિયે પોઈન્ટ મેળવવા ક્વિઝ રમો.
        </p>
      )}

      {/* Rules */}
      <section className="bg-white rounded-2xl shadow-card p-5">
        <h2 className="font-bold text-navy-900 mb-3">નિયમો</h2>
        <ul className="space-y-2 text-sm text-navy-700">
          <li className="flex gap-2">
            <span className="text-brand-orange font-bold">1.</span>
            10 પ્રશ્નની ક્વિઝમાં દરેક સાચા જવાબના 1 પોઈન્ટ મળે છે.
          </li>
          <li className="flex gap-2">
            <span className="text-brand-orange font-bold">2.</span>
            દરેક ક્વિઝનું પરિણામ અલગ ગણાય છે. 2 ક્વિઝ રમો તો બંનેના પોઈન્ટ જોડાય છે.
          </li>
          <li className="flex gap-2">
            <span className="text-brand-orange font-bold">3.</span>
            લીડરબોર્ડ દર સોમવારે (ભારત સમય) ફરી શરૂ થાય છે. ફક્ત ટોચના 10 વિદ્યાર્થીઓ દેખાય છે, અને દરેક ધોરણનું અલગ લીડરબોર્ડ છે.
          </li>
          <li className="flex gap-2">
            <span className="text-brand-orange font-bold">4.</span>
            1લા સ્થાને ડાયમંડ, 2જા સ્થાને ગોલ્ડ અને 3જા સ્થાને સિલ્વર બેજ મળે છે.
          </li>
        </ul>
      </section>
    </div>
  )
}
