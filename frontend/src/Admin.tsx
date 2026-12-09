import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight } from 'lucide-react'
import { useRef, useState, type FormEvent, type ReactNode } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { api, type Movement, type Page, type Wallet } from './api'
import { dateTime, money, statuses, types } from './format'
import { usePerson } from './shells'
import { ConfirmationDialog, DataTable, EmptyState, ErrorState, MovementTable, Pagination, Skeleton, StatusBadge, Title, Toast } from './ui'

type Report = {id: number; started_at: string; finished_at: string; accounts: number; journals: number; anomalies: Record<string, string | number>[]}
type AdminWallet = Wallet & {name: string; email: string; transactions?: Movement[]}
type Posting = {id: number; account: number; side: string; amount: number; reference: string; operation_id: string}
type Audit = {id: number; actor: string | null; action: string; target: string; created_at: string; reason: string; outcome: string}
type AdminMovement = Movement & {owner: string; postings: Posting[]; snapshots: {wallet: string; name: string; before: number; after: number}[]}

export function Overview() {
  const query = useQuery({queryKey:['admin-overview'], queryFn: () => api<{
    wallets: number; suspended: number; succeeded: number; failed: number
    volumes: {kind: keyof typeof types; volume: number; count: number}[]; latest_report: Report | null
  }>('/admin/overview/')})
  if (query.isPending) return <Skeleton/>
  if (query.isError) return <ErrorState error={query.error} retry={() => void query.refetch()}/>
  const info = query.data
  return <><Title>Supervision</Title><section className="panel summaries">
    {Object.entries({'Portefeuilles':info.wallets, 'Suspendus':info.suspended, 'Opérations réussies':info.succeeded, 'Opérations refusées':info.failed})
      .map(([label, value]) => <div key={label}><span>{label}</span><strong>{value}</strong></div>)}
  </section>
    <div className="dashboard-grid"><section className="panel"><div className="section-heading"><h2>Volumes comptabilisés</h2></div>
      {info.volumes.length ? <DataTable headings={['Type', 'Nombre', 'Montant']}>{info.volumes.map(({kind, volume, count}) =>
        <tr key={kind}><th scope="row">{types[kind]}</th><td>{count}</td><td className="numeric">{money(volume)}</td></tr>)}</DataTable> :
        <EmptyState title="Aucune opération comptabilisée"/>}
    </section><section className="panel settings-panel"><h2>Dernière réconciliation</h2>
      {info.latest_report ? <><p>{dateTime(info.latest_report.finished_at)}</p><p>{info.latest_report.anomalies.length} anomalie(s)</p></> :
        <p>Aucun contrôle effectué.</p>}<Link to="/admin-console/reconciliation">Voir la réconciliation <ArrowRight size={16}/></Link>
    </section></div></>
}

function AdminList<T>({title, resource, headings, row, filters, action}: {
  title: string; resource: string; headings: string[]; row: (item: T) => ReactNode
  filters?: {name: string; label: string}[]; action?: ReactNode
}) {
  const [params, setParams] = useSearchParams()
  const query = useQuery({queryKey:['admin', resource, params.toString()],
    queryFn: () => api<Page<T>>('/admin/' + resource + '/?' + params)})
  const filterKey = new URLSearchParams(params)
  filterKey.delete('page')
  return <><Title action={action}>{title}</Title><section className="panel">
    {filters && <form className="filters" key={filterKey.toString()} onSubmit={event => {
      event.preventDefault()
      setParams(Object.fromEntries([...new FormData(event.currentTarget)].filter(([, value]) => value !== '').map(([key, value]) => [key, String(value)])))
    }}>{filters.map(({name, label}) => <label className="field" key={name}><span>{label}</span>
      <input name={name} defaultValue={params.get(name) || ''}/></label>)}
      <div className="filter-actions"><button className="button secondary">Rechercher</button>
        <button className="text-button" type="button" onClick={() => setParams({})}>Effacer</button></div></form>}
    {query.isPending ? <Skeleton/> : query.isError ? <ErrorState error={query.error} retry={() => void query.refetch()}/> :
      query.data.results.length ? <><DataTable headings={headings}>{query.data.results.map(row)}</DataTable><Pagination page={query.data}/></> : <EmptyState/>}
  </section></>
}

export function AdminWallets({users = false}: {users?: boolean}) {
  const section = users ? 'users' : 'wallets'
  return <AdminList<AdminWallet> title={users ? 'Utilisateurs' : 'Portefeuilles'} resource={section}
    filters={[{name:'query', label:'Nom, adresse e-mail ou identifiant'}]} headings={['Titulaire', 'Identifiant Wallet', 'Statut', 'Solde']}
    row={item => <tr key={item.id}><th scope="row"><Link to={'/admin-console/' + section + '/' + item.id}>{item.name || item.email}</Link><small>{item.email}</small></th>
      <td className="identifier">{item.id}</td><td>{item.suspended ? 'Suspendu' : 'Actif'}</td><td className="numeric">{money(item.balance)}</td></tr>}/>
}

function SensitiveForm({action, submit, password = false}: {action: string; submit: (body: Record<string, string>) => Promise<void>; password?: boolean}) {
  const [error, setError] = useState<unknown>()
  const [pending, setPending] = useState(false)
  const [success, setSuccess] = useState(false)
  const locked = useRef(false)
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (locked.current) return
    locked.current = true
    const form = event.currentTarget
    const payload = Object.fromEntries([...new FormData(form)].map(([key, value]) => [key, String(value)]))
    if (password) form.querySelector<HTMLInputElement>('input[type=password]')!.value = ''
    setError(undefined); setPending(true)
    try {await submit(payload); setSuccess(true)}
    catch (problem) {setError(problem)}
    finally {locked.current = false; setPending(false)}
  }
  return <form className="form-stack" onSubmit={event => void save(event)}>
    <label className="field"><span>Motif</span><textarea name="reason" required maxLength={140}/></label>
    {password && <label className="field"><span>Mot de passe actuel</span><input name="current_password" type="password" required autoComplete="current-password"/></label>}
    {!!error && <ErrorState error={error}/>}
    {success && <Toast>Action enregistrée.</Toast>}
    <button className="button" disabled={pending || success}>{pending ? 'Traitement…' : action}</button>
  </form>
}

export function AdminWalletDetail({users = false}: {users?: boolean}) {
  const {id} = useParams()
  const {data: person} = usePerson()
  const section = users ? 'users' : 'wallets'
  const cache = useQueryClient()
  const query = useQuery({queryKey:['admin-wallet', id], queryFn: () => api<AdminWallet>('/admin/' + section + '/' + id + '/')})
  if (query.isPending) return <Skeleton/>
  if (query.isError) return <ErrorState error={query.error} retry={() => void query.refetch()}/>
  const item = query.data
  const label = item.suspended ? 'Réactiver' : 'Suspendre'
  return <><Title description={item.email} action={person?.permissions.includes('core.suspend_wallet') &&
    <ConfirmationDialog label={label} title={label + ' le portefeuille'}>
      <SensitiveForm action={label} submit={async fields => {
        await api('/admin/wallets/' + id + '/' + (item.suspended ? 'reactivate' : 'suspend') + '/', {method:'POST', body:fields})
        await query.refetch()
        void cache.invalidateQueries({queryKey:['admin']})
        void cache.invalidateQueries({queryKey:['admin-overview']})
      }}/>
    </ConfirmationDialog>}>{item.name || 'Portefeuille'}</Title>
    <section className="panel settings-panel"><dl className="details">
      <div><dt>Identifiant Wallet</dt><dd className="identifier">{item.id}</dd></div><div><dt>Statut</dt><dd>{item.suspended ? 'Suspendu' : 'Actif'}</dd></div>
      <div><dt>Solde disponible</dt><dd>{money(item.balance)}</dd></div></dl></section>
    <section className="panel"><div className="section-heading"><h2>Mouvements récents</h2></div>
      {item.transactions?.length ? <MovementTable rows={item.transactions} prefix="/admin-console/transactions/"/> : <EmptyState/>}
    </section></>
}

function postingRow(line: Posting) {
  return <tr key={line.id}><th scope="row"><Link className="identifier" to={'/admin-console/transactions/' + line.operation_id}>{line.reference}</Link></th>
    <td>{line.account}</td><td>{line.side}</td><td className="numeric">{money(line.amount)}</td></tr>
}
const postingHeadings = ['Référence', 'Compte', 'Sens', 'Montant']

export function AdminTransactionDetail() {
  const {id = ''} = useParams()
  const {data: person} = usePerson()
  const [inverse, setInverse] = useState<string>()
  const attempt = useRef<{reason: string; key: string} | null>(null)
  const query = useQuery({queryKey:['admin-movement', id], queryFn: () => api<AdminMovement>('/admin/transactions/' + id + '/')})
  if (query.isPending) return <Skeleton/>
  if (query.isError) return <ErrorState error={query.error} retry={() => void query.refetch()}/>
  const item = query.data
  const inverseId = inverse || item.reversal_id
  return <><Title description={item.reference}
    action={(item.status === 'SUCCEEDED' && item.kind !== 'REVERSAL' || !!inverse) && person?.permissions.includes('core.reverse_transaction') &&
      <ConfirmationDialog label="Compenser" title="Compenser intégralement l’opération">
        {inverse ? <p>Compensation enregistrée.</p> : <SensitiveForm action="Confirmer la compensation" password submit={async fields => {
          if (attempt.current?.reason !== fields.reason) {
            attempt.current = {reason: fields.reason, key:crypto.randomUUID()}
          }
          const result = await api<Movement>('/admin/transactions/' + id + '/reverse/', {
            method:'POST', body:fields, key:attempt.current.key,
          })
          setInverse(result.id)
          await query.refetch()
        }}/>}
      </ConfirmationDialog>}>{types[item.kind]} · {money(item.amount)}</Title>
    <div className="panel settings-panel"><StatusBadge status={item.status}/><dl className="details">
      <div><dt>Titulaire</dt><dd>{item.owner}</dd></div><div><dt>Contrepartie</dt><dd>{item.counterparty}</dd></div>
      {item.note && <div><dt>Motif</dt><dd>{item.note}</dd></div>}
      <div><dt>Création</dt><dd>{dateTime(item.created_at)}</dd></div>
      {item.completed_at && <div><dt>{statuses[item.status === 'REVERSED' ? 'SUCCEEDED' : item.status]}</dt><dd>{dateTime(item.completed_at)}</dd></div>}
      {item.reversed_at && <div><dt>Compensée</dt><dd>{dateTime(item.reversed_at)}</dd></div>}
    </dl>{item.original_id && <Link to={'/admin-console/transactions/' + item.original_id}>Voir l’opération originale</Link>}
      {inverseId && <Link to={'/admin-console/transactions/' + inverseId}>Voir la compensation</Link>}</div>
    <section className="panel"><div className="section-heading"><h2>Journal de l’opération</h2>
      {item.postings.length > 0 && <p>Débit et crédit · {money(item.amount)} chacun</p>}</div>
      {item.postings.length ? <DataTable headings={postingHeadings}>{item.postings.map(postingRow)}</DataTable> : <EmptyState title="Aucune écriture"/>}</section>
    {item.snapshots.length > 0 && <section className="panel"><div className="section-heading"><h2>Soldes historiques</h2></div>
      <DataTable headings={['Titulaire', 'Avant', 'Après']}>{item.snapshots.map(snap =>
        <tr key={snap.wallet}><th scope="row">{snap.name}</th><td className="numeric">{money(snap.before)}</td><td className="numeric">{money(snap.after)}</td></tr>)}</DataTable>
    </section>}</>
}

export const Ledger = () => <AdminList<Posting> title="Journal comptable" resource="ledger" headings={postingHeadings} row={postingRow}
  filters={[{name:'reference', label:'Référence'}, {name:'account', label:'Compte'}]}/>

export const AuditTrail = () => <AdminList<Audit> title="Audit" resource="audit" headings={['Action', 'Acteur', 'Date', 'Objet', 'Résultat', 'Motif']}
  row={item => <tr key={item.id}><th scope="row">{item.action}</th><td>{item.actor || 'Système'}</td><td>{dateTime(item.created_at)}</td>
    <td className="identifier">{item.target}</td><td>{item.outcome === 'FAILED' ? 'Refus' : 'Réussite'}</td><td>{item.reason || '—'}</td></tr>}/>

export function Reconciliation() {
  const {data: person} = usePerson()
  const cache = useQueryClient()
  const [error, setError] = useState<unknown>()
  const [busy, setBusy] = useState(false)
  async function run() {
    setBusy(true); setError(undefined)
    try {
      await api('/admin/reconciliation/run/', {method:'POST'})
      await cache.invalidateQueries({queryKey:['admin', 'reconciliation']})
      void cache.invalidateQueries({queryKey:['admin-overview']})
    } catch (problem) {setError(problem)}
    finally {setBusy(false)}
  }
  return <>{!!error && <ErrorState error={error}/>}<AdminList<Report> title="Réconciliation" resource="reconciliation"
    action={person?.permissions.includes('core.run_reconciliation') && <button className="button" disabled={busy} onClick={() => void run()}>{busy ? 'Vérification…' : 'Exécuter un contrôle'}</button>}
    headings={['Contrôle', 'Comptes', 'Journaux', 'Anomalies']}
    row={item => <tr key={item.id}><th scope="row">{dateTime(item.finished_at)}</th><td>{item.accounts}</td>
      <td>{item.journals}</td><td>{item.anomalies.length ? <details><summary>{item.anomalies.length} anomalie(s)</summary>
        <ul>{item.anomalies.map((anomaly, index) => <li key={index}>{Object.entries(anomaly).map(([key, value]) => key + ' ' + value).join(' · ')}</li>)}</ul>
      </details> : 'Aucune'}</td></tr>}/></>
}
