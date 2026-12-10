import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import {
  BarChart3, BookOpen, ChevronLeft, CreditCard, Database, GraduationCap,
  LayoutDashboard, ListTree, LogOut,
} from 'lucide-react'
import Logo from '../../components/Logo'
import { useAuth } from '../../contexts/AuthContext'

const nav = [
  { to: '/admin', label: 'ડેશબોર્ડ', icon: LayoutDashboard, end: true },
  { to: '/admin/students', label: 'વિદ્યાર્થીઓ', icon: GraduationCap },
  { to: '/admin/subjects', label: 'વિષયો', icon: BookOpen },
  { to: '/admin/chapters', label: 'પ્રકરણો', icon: ListTree },
  { to: '/admin/knowledge', label: 'જ્ઞાન કોશ', icon: Database },
  { to: '/admin/subscriptions', label: 'સબસ્ક્રિપ્શન', icon: CreditCard },
  { to: '/admin/analytics', label: 'વિશ્લેષણ', icon: BarChart3 },
]

export default function AdminLayout() {
  const navigate = useNavigate()
  const { logout } = useAuth()
  return (
    <div className="flex h-full">
      <aside className="hidden md:flex w-60 flex-col bg-navy-950 text-white px-4 py-5">
        <div className="flex items-center gap-2 mb-8">
          <Logo size={36} withText={false} />
          <div>
            <div className="font-bold text-sm">Gyan Sathi</div>
            <div className="text-[10px] text-white/50 font-semibold tracking-widest">ADMIN PANEL</div>
          </div>
        </div>
        <nav className="flex-1 space-y-1">
          {nav.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition ${
                  isActive ? 'bg-white/15 text-white' : 'text-white/60 hover:bg-white/10 hover:text-white'
                }`
              }
            >
              <Icon size={17} />
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="space-y-1 pt-2 border-t border-white/10">
          <button
            onClick={() => navigate('/dashboard')}
            className="flex w-full items-center gap-2 rounded-xl px-3 py-2.5 text-sm text-white/60 hover:bg-white/10"
          >
            <ChevronLeft size={16} /> સ્ટુડન્ટ વ્યૂ
          </button>
          <button
            onClick={logout}
            className="flex w-full items-center gap-2 rounded-xl px-3 py-2.5 text-sm text-white/60 hover:bg-white/10 hover:text-white"
          >
            <LogOut size={16} /> લોગ આઉટ
          </button>
        </div>
      </aside>

      <div className="flex-1 flex flex-col min-w-0">
        <header className="md:hidden sticky top-0 z-20 bg-navy-950 text-white px-3 py-2 space-y-2">
          <div className="flex items-center gap-2">
            <Logo size={28} withText={false} />
            <span className="text-sm font-bold">એડમિન પેનલ</span>
            <button
              onClick={logout}
              aria-label="Logout"
              className="ml-auto shrink-0 rounded-full p-2 text-white/70 hover:bg-white/10 hover:text-white"
            >
              <LogOut size={16} />
            </button>
          </div>
          <nav className="grid grid-cols-2 gap-1.5">
            {nav.map(({ to, label, end }) => (
              <NavLink
                key={to}
                to={to}
                end={end}
                className={({ isActive }) =>
                  `rounded-lg px-2 py-1.5 text-center text-xs font-medium ${
                    isActive ? 'bg-white text-navy-900' : 'bg-white/10 text-white/80'
                  }`
                }
              >
                {label}
              </NavLink>
            ))}
          </nav>
        </header>
        <main className="flex-1 overflow-y-auto bg-slate-50">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
