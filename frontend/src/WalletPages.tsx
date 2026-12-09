import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowDownLeft, ArrowRight, ArrowUpRight, Download, Star } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api, apiPath, type Beneficiary, type Movement, type Page, type Summary } from './api'
import { dateTime, integer, money, statuses, types } from './format'
import { usePerson } from './shells'
import { BalanceCard, ChartTooltip, EmptyState, ErrorState, MoneyText, MovementTable, Pagination, ReceiptView, Skeleton, Title, operationIcons } from './ui'

export const walletActions = [
  {path:'deposit', label:'Déposer', detail:'Ajouter des fonds simulés', kind:'DEPOSIT'},
  {path:'transfer', label:'Transférer', detail:'Envoyer à un bénéficiaire', kind:'TRANSFER'},
  {path:'withdraw', label:'Retirer', detail:'Simuler une sortie de fonds', kind:'WITHDRAW'},
] as const

export function Dashboard() {
  const query = useQuery({queryKey: ['summary'], queryFn: () => api<Summary>('/wallet/summary/')})
  const {data: person} = usePerson()
  if (query.isPending) return <Skeleton/>
  if (query.isError) return <ErrorState error={query.error} retry={() => void query.refetch()}/>
  const {wallet, incoming, outgoing, recent, series} = query.data
  const month = new Intl.DateTimeFormat('fr-FR', {month:'long', year:'numeric', timeZone: import.meta.env.VITE_TIME_ZONE || 'Africa/Douala'}).format(new Date())
  return <>
    <Title description={`Bonjour, ${person?.first_name || ''}. Consultez et gérez votre portefeuille.`}>Tableau de bord</Title>
    {wallet.suspended && <p className="error" role="status">Votre portefeuille est suspendu. Votre historique reste accessible.</p>}
    {!person?.pin_set && <div className="inline-note">Configurez votre PIN pour effectuer votre première opération.
      <Link to="/app/profile#pin">Configurer le PIN <ArrowRight size={16}/></Link></div>}
    <div className="dashboard-grid">
      <BalanceCard balance={wallet.balance} id={wallet.id}/>
      <section className="panel quick-actions"><h2>Opérations</h2><div>
        {walletActions.map(({path, label, detail, kind}) => {
          const Icon = operationIcons[kind]
          const content = <><span className="operation-icon"><Icon size={19}/></span><span><strong>{label}</strong><small>{detail}</small></span><ArrowRight size={16}/></>
          return wallet.suspended ? <span className="quick-action disabled" key={kind}>{content}</span> :
            <Link className="quick-action" to={person?.pin_set ? '/app/' + path : '/app/profile#pin'} key={kind}>{content}</Link>
        })}
      </div></section>
    </div>
    <section className="panel flows">
      <div className="section-heading"><div><h2>Mouvements du mois</h2><p>{month}</p></div></div>
      <div className="flow-metrics"><div><span><ArrowDownLeft size={15}/> Entrées</span><strong><MoneyText value={incoming}/></strong></div>
        <div><span><ArrowUpRight size={15}/> Sorties</span><strong><MoneyText value={outgoing}/></strong></div></div>
      {series.length ? <div className="chart" aria-label="Entrées et sorties par jour">
        <ResponsiveContainer width="100%" height={170}>
          <BarChart data={series.map(point => ({...point, date: point.date.slice(8) + '/' + point.date.slice(5, 7)}))} margin={{left: 12}}>
            <CartesianGrid vertical={false} stroke="var(--border)" strokeDasharray="3 4"/>
            <XAxis dataKey="date" axisLine={false} tickLine={false} tick={{fill:'var(--muted)', fontSize:11}}/>
            <YAxis axisLine={false} tickLine={false} width={46} tickFormatter={integer} tick={{fill:'var(--muted)', fontSize:11}}/>
            <Tooltip content={<ChartTooltip/>} cursor={{fill:'var(--surface-muted)'}}/>
            <Bar dataKey="incoming" name="Entrées" fill="var(--chart-in)" radius={[4,4,0,0]} maxBarSize={30} isAnimationActive={false}/>
            <Bar dataKey="outgoing" name="Sorties" fill="var(--chart-out)" radius={[4,4,0,0]} maxBarSize={30} isAnimationActive={false}/>
          </BarChart>
        </ResponsiveContainer><ul className="sr-only">{series.map(day => <li key={day.date}>{day.date}, entrées {money(day.incoming)}, sorties {money(day.outgoing)}</li>)}</ul>
      </div> : <p className="quiet-empty">Aucun mouvement comptabilisé ce mois-ci.</p>}
    </section>
    <section className="panel latest"><div className="section-heading"><h2>Transactions récentes</h2><Link to="/app/transactions">Tout afficher <ArrowRight size={16}/></Link></div>
      {recent.length ? <MovementTable rows={recent}/> : <EmptyState title="Votre historique est vide">
        {!wallet.suspended && <Link to={person?.pin_set ? '/app/deposit' : '/app/profile#pin'}>Effectuer un dépôt simulé</Link>}
      </EmptyState>}
    </section>
  </>
}

export function HistoryFilters({admin = false}: {admin?: boolean}) {
  const [params, setParams] = useSearchParams()
  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const entries = new FormData(event.currentTarget)
    setParams(Object.fromEntries([...entries].filter(([, value]) => value !== '').map(([key, value]) => [key, String(value)])))
  }
  return <form className="filters" key={params.toString().replace(/(?:^|&)page=\d+/g, '')} onSubmit={apply}>
    <label className="field"><span>Référence</span><input name="reference" placeholder="Rechercher" maxLength={36} defaultValue={params.get('reference') || ''}/></label>
    <label className="field"><span>Type</span><select name="kind" defaultValue={params.get('kind') || ''}><option value="">Tous les types</option>
      {Object.entries(types).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>
    <label className="field"><span>Statut</span><select name="status" defaultValue={params.get('status') || ''}><option value="">Tous les statuts</option>
      {Object.entries(statuses).filter(([key]) => admin || key !== 'PENDING').map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>
    <label className="field"><span>Du</span><input name="start" type="date" defaultValue={params.get('start') || ''}/></label>
    <label className="field"><span>Au</span><input name="end" type="date" defaultValue={params.get('end') || ''}/></label>
    <label className="field"><span>Minimum (FCFA)</span><input name="minimum" type="number" min="1" defaultValue={params.get('minimum') || ''}/></label>
    <label className="field"><span>Maximum (FCFA)</span><input name="maximum" type="number" min="1" defaultValue={params.get('maximum') || ''}/></label>
    <div className="filter-actions"><button className="button secondary">Filtrer</button>
      <button className="text-button" type="button" onClick={() => {setParams({}); (document.activeElement as HTMLElement)?.blur()}}>Effacer</button></div>
  </form>
}

export function Transactions({admin = false}: {admin?: boolean}) {
  const [params] = useSearchParams()
  const query = useQuery({queryKey: ['transactions', admin, params.toString()],
    queryFn: () => api<Page<Movement>>((admin ? '/admin' : '') + '/transactions/?' + params.toString())})
  const [exporting, setExporting] = useState(false)
  const [exportError, setExportError] = useState<unknown>()
  const exportParams = new URLSearchParams(params)
  exportParams.delete('page')
  async function download() {
    setExporting(true)
    setExportError(undefined)
    try {
      const response = await fetch(apiPath('/transactions/export/?' + exportParams))
      if (!response.ok) {
        const failure = await response.json().catch(() => null)
        throw new Error(failure?.fields?.end?.[0] || failure?.fields?.start?.[0] || failure?.message || 'Export indisponible.')
      }
      const url = URL.createObjectURL(await response.blob())
      const link = document.createElement('a')
      link.href = url
      link.download = 'ledgerpay-transactions.csv'
      link.click()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (problem) { setExportError(problem) }
    finally { setExporting(false) }
  }
  return <><Title description={admin ? 'Suivez les opérations sur l’ensemble des portefeuilles.' : 'Retrouvez les mouvements de votre portefeuille.'}
    action={!admin && <button className="button secondary" disabled={exporting} onClick={() => void download()}><Download size={17}/>{exporting ? 'Export…' : 'Exporter CSV'}</button>}>Transactions</Title>
    {!!exportError && <ErrorState error={exportError}/>}
    <section className="panel"><HistoryFilters admin={admin}/>
      {query.isPending ? <Skeleton/> : query.isError ? <ErrorState error={query.error} retry={() => void query.refetch()}/> :
        query.data.results.length ? <><MovementTable rows={query.data.results} prefix={admin ? '/admin-console/transactions/' : undefined}/><Pagination page={query.data}/></> :
          <EmptyState title="Aucun mouvement pour ces critères">{!admin && <Link to="/app/deposit">Effectuer un dépôt simulé</Link>}</EmptyState>}
    </section>
  </>
}

export function TransactionDetail() {
  const {id} = useParams()
  const query = useQuery({queryKey: ['transaction', id], queryFn: () => api<Movement>('/transactions/' + id + '/')})
  if (query.isPending) return <Skeleton/>
  if (query.isError) return <ErrorState error={query.error} retry={() => void query.refetch()}/>
  return <><Title action={<Link className="button secondary" to="/app/transactions">Toutes les transactions</Link>}>Détail de l’opération</Title>
    <div className="panel form-panel"><ReceiptView item={query.data}/><ol className="timeline">
      <li>Brouillon créé · {dateTime(query.data.created_at)}</li>
      {query.data.completed_at && <li>{statuses[query.data.status === 'REVERSED' ? 'SUCCEEDED' : query.data.status]} · {dateTime(query.data.completed_at)}</li>}
      {query.data.reversed_at && <li>Compensée · {dateTime(query.data.reversed_at)}</li>}
    </ol>{query.data.current_balance !== undefined && <p className="fine-print mt-4">Solde actuel du portefeuille · {money(query.data.current_balance)}</p>}</div></>
}

type Contacts = {recent: Beneficiary[]; favorites: Beneficiary[]}
export function Beneficiaries() {
  const client = useQueryClient()
  const query = useQuery({queryKey: ['beneficiaries'], queryFn: () => api<Contacts>('/beneficiaries/')})
  const change = useMutation({mutationFn: ({id, remove}: {id: string; remove: boolean}) =>
    api('/beneficiaries/favorites/' + id + '/', {method: remove ? 'DELETE' : 'POST'}),
  onSuccess: () => client.invalidateQueries({queryKey: ['beneficiaries']})})
  return <><Title description="Retrouvez les portefeuilles de vos transferts." action={<Link className="button" to="/app/transfer">Nouveau transfert <ArrowRight size={17}/></Link>}>Bénéficiaires</Title>
    {!!change.error && <ErrorState error={change.error}/>}
    {query.isPending ? <Skeleton/> : query.isError ? <ErrorState error={query.error} retry={() => void query.refetch()}/> :
      <div className="dashboard-grid contact-grid">{(['favorites', 'recent'] as const).map(group =>
        <section className="panel" key={group}><div className="section-heading"><h2>{group === 'favorites' ? 'Favoris' : 'Récents'}</h2></div>
          {query.data[group].length ? <ul className="contact-list">{query.data[group].map(item => {
            const favorite = query.data.favorites.some(entry => entry.id === item.id)
            return <li key={item.id}><span className="avatar">{item.name[0]}</span><div><strong>{item.name}</strong><small>{item.masked_id}</small></div>
              <button className="icon-button" disabled={change.isPending} aria-pressed={favorite}
                aria-label={favorite ? 'Retirer des favoris' : 'Ajouter aux favoris'} onClick={() => {
                  if (item.id) change.mutate({id: item.id, remove: favorite})
                }}><Star size={18} fill={favorite ? 'currentColor' : 'none'}/></button>
              <Link to="/app/transfer" state={{beneficiary: item}}>Transférer</Link></li>
          })}</ul> : <EmptyState title={group === 'favorites' ? 'Aucun favori' : 'Aucun bénéficiaire récent'}/>}
        </section>)}</div>}
  </>
}
