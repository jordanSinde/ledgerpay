import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Activity, ArrowLeftRight, BookOpen, BrickWallShield, FlaskConical, LayoutDashboard, LogOut, Menu, ShieldCheck, UserRound, Users, Wallet, X } from 'lucide-react'
import { useEffect, useState, type PropsWithChildren } from 'react'
import { Link, NavLink, Navigate, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { api, ApiError, type Person } from './api'
import { Brand, ErrorState, Scene, Skeleton, Title } from './ui'

export const usePerson = () => useQuery({queryKey: ['me'], queryFn: () => api<Person>('/me/'), retry: false})
const clientLinks = [
  ['/app', 'Tableau de bord', LayoutDashboard], ['/app/transactions', 'Transactions', ArrowLeftRight],
  ['/app/beneficiaries', 'Bénéficiaires', Users], ['/app/profile', 'Profil et sécurité', UserRound],
] as const
const adminLinks = [
  ['/admin-console', 'Supervision', LayoutDashboard, 'view_financial_data'],
  ['/admin-console/users', 'Utilisateurs', Users, 'view_financial_data'],
  ['/admin-console/wallets', 'Portefeuilles', Wallet, 'view_financial_data'],
  ['/admin-console/transactions', 'Transactions', ArrowLeftRight, 'view_financial_data'],
  ['/admin-console/ledger', 'Journal comptable', BookOpen, 'view_financial_data'],
  ['/admin-console/reconciliation', 'Réconciliation', Activity, 'view_financial_data'],
  ['/admin-console/audit', 'Audit', BrickWallShield, 'view_audit'],
] as const

export function Gate({permission, children}: PropsWithChildren<{permission?: string}>) {
  const person = usePerson()
  const location = useLocation()
  if (person.isPending) return <main className="standalone"><Skeleton/></main>
  if (person.error instanceof ApiError && person.error.status === 401) {
    return <Navigate to="/login" state={{from: location.pathname + location.search}} replace/>
  }
  if (person.isError) return <main className="standalone"><ErrorState error={person.error} retry={() => void person.refetch()}/></main>
  if (!person.data || (permission && !person.data.permissions.includes('core.' + permission))) return <Missing forbidden/>
  return children
}

export function Missing({forbidden = false}: {forbidden?: boolean}) {
  return <main className="standalone"><Brand/><Title>{forbidden ? 'Accès refusé' : 'Page introuvable'}</Title>
    <Link className="button secondary" to="/">Revenir à l’accueil</Link></main>
}

function Shell({admin = false}: {admin?: boolean}) {
  const [expanded, setExpanded] = useState(false)
  const [logoutError, setLogoutError] = useState<unknown>()
  const location = useLocation()
  const navigate = useNavigate()
  const client = useQueryClient()
  const {data: person} = usePerson()
  const permissions = person?.permissions || []
  useEffect(() => {
    setExpanded(false)
  }, [location.pathname])
  async function signOut() {
    setLogoutError(undefined)
    try {
      await api('/auth/logout/', {method: 'POST'})
      client.clear()
      for (const key of Object.keys(sessionStorage)) if (key.startsWith('ledgerpay:')) sessionStorage.removeItem(key)
      navigate('/login', {replace: true})
    } catch (problem) { setLogoutError(problem) }
  }
  return <div className="app-shell">
    <a className="skip" href="#main-content">Aller au contenu</a>
    <aside className={'sidebar ' + (expanded ? 'expanded' : '')}>
      <div className="sidebar-top"><Brand/><button className="mobile-toggle icon-button" aria-label={expanded ? 'Fermer le menu' : 'Ouvrir le menu'}
        aria-controls="sidebar-links" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>{expanded ? <X/> : <Menu/>}</button></div>
      <div className="sidebar-content" id="sidebar-links">
        <p className="sidebar-label">{admin ? 'Administration' : 'Mon espace'}</p>
        <nav aria-label={admin ? 'Administration' : 'Mon portefeuille'}>
          {(admin ? adminLinks.filter(link => permissions.includes('core.' + link[3])) : clientLinks).map(([href, label, Icon]) =>
            <NavLink key={href} to={href} end={href === '/app' || href === '/admin-console'}><Icon size={18}/>{label}</NavLink>)}
          {permissions.includes('core.use_lab') && <NavLink to="/lab"><FlaskConical size={18}/>Laboratoire</NavLink>}
        </nav>
        <div className="sidebar-bottom">
          {admin ? <Link to="/app"><Wallet size={17}/> Espace portefeuille</Link> :
            permissions.includes('core.view_financial_data') && <Link to="/admin-console"><ShieldCheck size={17}/> Administration</Link>}
          <div className="sidebar-account"><span className="avatar">{person?.first_name[0]}{person?.last_name[0]}</span>
            <span><strong>{person?.first_name} {person?.last_name}</strong><small>{admin ? 'Gestion des opérations' : 'Portefeuille de simulation'}</small></span>
            <button className="icon-button" aria-label="Se déconnecter" onClick={() => void signOut()}><LogOut size={17}/></button>
          </div>
          {!!logoutError && <ErrorState error={logoutError}/>}
        </div>
      </div>
    </aside>
    <main id="main-content" className="app-main">
      <header className="app-top"><span>{admin ? 'Console d’administration' : 'Espace portefeuille'}</span><span className="mode"><i/> Mode simulation</span></header>
      <div className="app-content"><Scene key={location.pathname}><Outlet/></Scene></div>
    </main>
  </div>
}

export const AppShell = () => <Shell/>
export const AdminShell = () => <Shell admin/>
