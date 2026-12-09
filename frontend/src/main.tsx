import '@fontsource-variable/manrope'
import './styles.css'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { lazy, Suspense, useLayoutEffect } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Route, Routes, useLocation } from 'react-router-dom'
import { Landing } from './Landing'
import { AdminShell, AppShell, Gate, Missing } from './shells'
import { Skeleton } from './ui'

const Auth = lazy(() => import('./Auth').then(module => ({default:module.Auth})))
const Dashboard = lazy(() => import('./WalletPages').then(module => ({default:module.Dashboard})))
const Beneficiaries = lazy(() => import('./WalletPages').then(module => ({default:module.Beneficiaries})))
const Transactions = lazy(() => import('./WalletPages').then(module => ({default:module.Transactions})))
const TransactionDetail = lazy(() => import('./WalletPages').then(module => ({default:module.TransactionDetail})))
const OperationEntry = lazy(() => import('./Operations').then(module => ({default:module.OperationEntry})))
const ConfirmOperation = lazy(() => import('./Operations').then(module => ({default:module.ConfirmOperation})))
const OperationSuccess = lazy(() => import('./Operations').then(module => ({default:module.OperationSuccess})))
const Profile = lazy(() => import('./Profile').then(module => ({default:module.Profile})))
const Overview = lazy(() => import('./Admin').then(module => ({default:module.Overview})))
const AdminWallets = lazy(() => import('./Admin').then(module => ({default:module.AdminWallets})))
const AdminWalletDetail = lazy(() => import('./Admin').then(module => ({default:module.AdminWalletDetail})))
const AdminTransactionDetail = lazy(() => import('./Admin').then(module => ({default:module.AdminTransactionDetail})))
const Ledger = lazy(() => import('./Admin').then(module => ({default:module.Ledger})))
const AuditTrail = lazy(() => import('./Admin').then(module => ({default:module.AuditTrail})))
const Reconciliation = lazy(() => import('./Admin').then(module => ({default:module.Reconciliation})))
const Lab = lazy(() => import('./Lab').then(module => ({default:module.Lab})))

function ScrollToPage() {
  const {pathname, hash} = useLocation()
  useLayoutEffect(() => {
    if (!hash) window.scrollTo(0, 0)
  }, [pathname, hash])
  return null
}

const query = new QueryClient({defaultOptions:{queries:{retry:1, staleTime:15_000}}})

createRoot(document.getElementById('root')!).render(
  <QueryClientProvider client={query}><BrowserRouter><ScrollToPage/><Suspense fallback={<div className="standalone"><Skeleton/></div>}><Routes>
    <Route path="/" element={<Landing/>}/>
    <Route path="/login" element={<Auth register={false} key="login"/>}/>
    <Route path="/register" element={<Auth register key="register"/>}/>
    <Route path="/app" element={<Gate><AppShell/></Gate>}>
      <Route index element={<Dashboard/>}/>
      <Route path="deposit" element={<OperationEntry kind="DEPOSIT"/>}/>
      <Route path="transfer" element={<OperationEntry kind="TRANSFER"/>}/>
      <Route path="withdraw" element={<OperationEntry kind="WITHDRAW"/>}/>
      <Route path="operations/:id/confirm" element={<ConfirmOperation/>}/>
      <Route path="operations/:id/success" element={<OperationSuccess/>}/>
      <Route path="transactions" element={<Transactions/>}/>
      <Route path="transactions/:id" element={<TransactionDetail/>}/>
      <Route path="beneficiaries" element={<Beneficiaries/>}/>
      <Route path="profile" element={<Profile/>}/>
    </Route>
    <Route path="/admin-console" element={<Gate><AdminShell/></Gate>}>
      <Route index element={<Gate permission="view_financial_data"><Overview/></Gate>}/>
      <Route path="users" element={<Gate permission="view_financial_data"><AdminWallets users/></Gate>}/>
      <Route path="users/:id" element={<Gate permission="view_financial_data"><AdminWalletDetail users/></Gate>}/>
      <Route path="wallets" element={<Gate permission="view_financial_data"><AdminWallets/></Gate>}/>
      <Route path="wallets/:id" element={<Gate permission="view_financial_data"><AdminWalletDetail/></Gate>}/>
      <Route path="transactions" element={<Gate permission="view_financial_data"><Transactions admin/></Gate>}/>
      <Route path="transactions/:id" element={<Gate permission="view_financial_data"><AdminTransactionDetail/></Gate>}/>
      <Route path="ledger" element={<Gate permission="view_financial_data"><Ledger/></Gate>}/>
      <Route path="reconciliation" element={<Gate permission="view_financial_data"><Reconciliation/></Gate>}/>
      <Route path="audit" element={<Gate permission="view_audit"><AuditTrail/></Gate>}/>
    </Route>
    <Route element={<Gate permission="use_lab"><AdminShell/></Gate>}><Route path="/lab" element={<Lab/>}/></Route>
    <Route path="*" element={<Missing/>}/>
  </Routes></Suspense></BrowserRouter></QueryClientProvider>,
)
