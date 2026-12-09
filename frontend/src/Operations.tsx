import { zodResolver } from '@hookform/resolvers/zod'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, ArrowRight, Info, Search } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useForm } from 'react-hook-form'
import { Link, Navigate, useLocation, useNavigate, useParams } from 'react-router-dom'
import { z } from 'zod'
import { api, ApiError, operationKey, type Beneficiary, type Movement, type Wallet } from './api'
import { messages, money, types } from './format'
import { usePerson } from './shells'
import { AmountInput, ErrorState, MoneyText, PinInput, ReceiptView, Skeleton, StepIndicator, Title } from './ui'

type ClientKind = 'DEPOSIT' | 'TRANSFER' | 'WITHDRAW'
const routes = {DEPOSIT: 'deposit', TRANSFER: 'transfer', WITHDRAW: 'withdraw', REVERSAL: 'transfer'}
const headings = {DEPOSIT: 'Déposer des fonds', TRANSFER: 'Transférer des fonds', WITHDRAW: 'Retirer des fonds'}
const operationPath = (id: string) => '/app/operations/' + id
const unknownKey = (id: string) => 'ledgerpay:unknown:' + id
const getOperation = (id?: string) => api<Movement>('/operations/' + id + '/')

export function OperationEntry({kind}: {kind: ClientKind}) {
  const query = useQuery({queryKey: ['wallet'], queryFn: () => api<Wallet>('/wallet/')})
  const person = usePerson()
  if (query.isPending) return <Skeleton/>
  if (query.isError) return <ErrorState error={query.error}/>
  if (!person.data?.pin_set) return <Navigate to="/app/profile#pin" replace/>
  return <><Title description="Les fonds et les contreparties externes sont simulés.">{headings[kind]}</Title>
    <div className="panel form-panel"><StepIndicator step={1}/>
      {query.data.suspended ? <p className="error" role="alert">Votre portefeuille est suspendu.</p> :
        <DraftForm wallet={query.data} kind={kind}/>}
    </div></>
}

function DraftForm({wallet, kind}: {wallet: Wallet; kind: ClientKind}) {
  const navigate = useNavigate()
  const location = useLocation()
  const [selected, setSelected] = useState<Beneficiary | undefined>(location.state?.beneficiary)
  const [lookup, setLookup] = useState('')
  const [searching, setSearching] = useState(false)
  const [searchError, setSearchError] = useState<unknown>()
  const [error, setError] = useState<unknown>()
  const form = useForm({
    resolver: zodResolver(z.object({
      amount: z.number({error:'Saisissez un montant.'}).int('Saisissez un montant entier.')
        .min(wallet.minimum, 'Le montant est trop faible.').max(wallet.maximum, 'Le montant dépasse la limite.'),
      note: z.string().max(140, 'Le motif est limité à 140 caractères.'),
    })),
    defaultValues: {note: ''},
  })
  async function search() {
    setSearchError(undefined)
    setSelected(undefined)
    if (!lookup.trim()) { setSearchError(new Error('Saisissez un e-mail, un téléphone ou un identifiant.')); return }
    setSearching(true)
    try { setSelected(await api<Beneficiary>('/beneficiaries/lookup/?' + new URLSearchParams({query:lookup.trim()}))) }
    catch (failure) {
      setSearchError(failure instanceof ApiError && failure.status === 404 ? new Error('Bénéficiaire introuvable ou indisponible.') : failure)
    } finally { setSearching(false) }
  }
  async function submit(values: {amount: number; note: string}) {
    setError(undefined)
    if (kind === 'TRANSFER' && !selected) { setError(new Error('Sélectionnez un bénéficiaire avant de continuer.')); return }
    try {
      const operation = await api<Movement>('/operations/', {method:'POST',
        body: {...values, kind, ...(selected && kind === 'TRANSFER' ? {destination:selected.selection} : {})}})
      navigate(operationPath(operation.id) + '/confirm')
    } catch (problem) { setError(problem) }
  }
  return <>
    {kind === 'TRANSFER' && <form className="beneficiary-search form-stack" onSubmit={event => {event.preventDefault(); void search()}}>
      <label className="field"><span>Bénéficiaire</span><input value={lookup} maxLength={254}
        placeholder="E-mail, téléphone ou identifiant wallet" onChange={event => {setLookup(event.target.value); setSelected(undefined)}}/></label>
      <button className="button secondary" disabled={searching}><Search size={16}/>{searching ? 'Recherche…' : 'Vérifier le bénéficiaire'}</button>
      {!!searchError && <ErrorState error={searchError}/>}
      {selected && <div className="inline-note" role="status"><strong>{selected.name}</strong><span>{selected.masked_id}</span></div>}
      <Link to="/app/beneficiaries">Choisir dans mes bénéficiaires</Link>
    </form>}
    <form className="form-stack" onSubmit={form.handleSubmit(submit)} noValidate>
      <AmountInput minimum={wallet.minimum} maximum={wallet.maximum} {...form.register('amount', {valueAsNumber: true})}/>
      {form.formState.errors.amount && <small className="negative" role="alert">{form.formState.errors.amount.message}</small>}
      {kind === 'DEPOSIT' && <div className="presets">{[5_000, 10_000, 25_000, 50_000].filter(value => value >= wallet.minimum && value <= wallet.maximum).map(value =>
        <button key={value} type="button" className="button secondary compact" onClick={() => form.setValue('amount', value, {shouldValidate:true})}>{money(value)}</button>)}</div>}
      {kind !== 'TRANSFER' && <div className="inline-note"><Info size={17}/>{kind === 'DEPOSIT' ? 'Moyen de dépôt' : 'Destination'} · Compte de simulation</div>}
      <label className="field"><span>Motif <small>(facultatif)</small></span><input maxLength={140} {...form.register('note')}/></label>
      <p className="fine-print">Solde disponible · {money(wallet.balance)}<br/>Frais · {money(0)}</p>
      {!!error && <ErrorState error={error}/>}
      <button className="button" disabled={form.formState.isSubmitting}>{form.formState.isSubmitting ? 'Préparation…' : 'Voir le récapitulatif'} <ArrowRight size={17}/></button>
    </form>
  </>
}

export function ConfirmOperation() {
  const {id = ''} = useParams()
  const cache = useQueryClient()
  const navigate = useNavigate()
  const operation = useQuery({queryKey:['operation', id], queryFn: () => getOperation(id), retry: false})
  const [pin, setPin] = useState('')
  const [error, setError] = useState<unknown>()
  const [busy, setBusy] = useState(false)
  const [unknown, setUnknown] = useState(() => !!sessionStorage.getItem(unknownKey(id)))
  const [lockedUntil, setLockedUntil] = useState(0)
  const [now, setNow] = useState(Date.now)
  const working = useRef(false)
  useEffect(() => { document.querySelector<HTMLHeadingElement>('.page-title h1')?.focus() }, [operation.isPending])
  useEffect(() => {
    if (lockedUntil <= Date.now()) return
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [lockedUntil])

  function record(result: Movement) {
    cache.setQueryData(['operation', id], result)
    if (result.status === 'PENDING') return
    sessionStorage.removeItem(unknownKey(id))
    setUnknown(false)
    void cache.invalidateQueries({queryKey:['summary']})
    void cache.invalidateQueries({queryKey:['wallet']})
    void cache.invalidateQueries({queryKey:['transactions']})
    void cache.invalidateQueries({queryKey:['beneficiaries']})
    if (result.status !== 'FAILED') navigate(operationPath(id) + '/success', {replace:true})
  }
  async function verify(attempts: number) {
    for (let attempt = 0; attempt < attempts; attempt++) {
      if (attempt) await new Promise(resolve => setTimeout(resolve, 1000))
      try {
        const result = await getOperation(id)
        record(result)
        if (result.status !== 'PENDING') return
      } catch { /* A missing response cannot resolve the operation. */ }
    }
  }
  async function run(action: () => Promise<void>) {
    if (working.current) return
    working.current = true
    setBusy(true)
    try { await action() }
    finally { working.current = false; setBusy(false) }
  }
  function submit(event: FormEvent) {
    event.preventDefault()
    void run(async () => {
      setError(undefined)
      sessionStorage.setItem(unknownKey(id), '1')
      const secret = pin
      setPin('')
      try {
        record(await api<Movement>('/operations/' + id + '/confirm/', {
          method:'POST', key:operationKey(id), body:{pin:secret},
        }))
      } catch (failure) {
        if (failure instanceof ApiError && failure.unknownOutcome) {
          setUnknown(true)
          await verify(3)
        } else {
          sessionStorage.removeItem(unknownKey(id))
          setUnknown(false)
          setError(failure)
          if (failure instanceof ApiError && failure.problem.retry_after) {
            setNow(Date.now())
            setLockedUntil(Date.now() + failure.problem.retry_after * 1000)
          }
          if (failure instanceof ApiError && failure.status === 409) await verify(1)
        }
      }
    })
  }
  if (operation.isPending) return <Skeleton/>
  if (operation.isError) return <ErrorState error={operation.error} retry={() => void operation.refetch()}/>
  const item = operation.data
  if (item.status === 'SUCCEEDED' || item.status === 'REVERSED') return <Navigate to={operationPath(id) + '/success'} replace/>
  const wait = Math.max(0, Math.ceil((lockedUntil - now) / 1000))
  return <><Title>Confirmer l’opération</Title><div className="panel form-panel"><StepIndicator step={2}/>
    <div className="receipt-heading"><span>{types[item.kind]}</span><strong><MoneyText value={item.amount}/></strong></div>
    <dl className="details"><div><dt>Contrepartie</dt><dd>{item.counterparty}</dd></div>
      <div><dt>Frais</dt><dd>{money(item.fee)}</dd></div><div><dt>Total</dt><dd>{money(item.amount + item.fee)}</dd></div>
      {item.estimate !== undefined && <div><dt>Solde estimé</dt><dd>{money(item.estimate)}</dd></div>}
      {item.note && <div><dt>Motif</dt><dd>{item.note}</dd></div>}</dl>
    <p className="fine-print">Le solde est vérifié à la confirmation. Aucun mouvement d’argent réel.</p>
    {item.status === 'FAILED' ? <div className="form-stack"><p role="alert" className="error">{messages[item.failure] || 'Opération refusée.'}</p>
      <Link className="button secondary" to={'/app/' + routes[item.kind]}>Corriger l’opération</Link></div> :
      <form className="form-stack" onSubmit={submit}>
        {unknown && <div role="status" className="inline-note"><div><strong>Vérification en cours</strong>
          <p>Le résultat est encore inconnu. Vérifiez le statut ou réessayez cette même opération.</p></div>
          <button className="button secondary compact" type="button" disabled={busy} onClick={() => void run(() => verify(3))}>Vérifier le statut</button></div>}
        {!!error && <ErrorState error={error}/>}
        <PinInput value={pin} onChange={event => setPin(event.target.value)} disabled={busy || wait > 0}/>
        {wait > 0 && <p role="status">Réessayez dans {wait} s.</p>}
        {error instanceof ApiError && error.problem.code === 'pin_required' && <Link to="/app/profile#pin">Configurer le PIN</Link>}
        {error instanceof ApiError && error.problem.code === 'key_conflict' ?
          <Link className="button secondary" to={'/app/' + routes[item.kind]}>Créer une nouvelle opération</Link> :
          <button className="button" disabled={busy || wait > 0}>{busy ? 'Vérification…' : unknown ? 'Réessayer la même opération' : 'Confirmer avec mon PIN'}<ArrowRight size={17}/></button>}
        {!unknown && !busy && <Link to={'/app/' + routes[item.kind]}><ArrowLeft size={16}/> Retour à la saisie</Link>}
      </form>}
    </div></>
}

export function OperationSuccess() {
  const {id} = useParams()
  const query = useQuery({queryKey:['operation', id], queryFn: () => getOperation(id), staleTime:0})
  if (query.isPending) return <Skeleton/>
  if (query.isError) return <ErrorState error={query.error} retry={() => void query.refetch()}/>
  if (!['SUCCEEDED', 'REVERSED'].includes(query.data.status)) return <Navigate to={operationPath(query.data.id) + '/confirm'} replace/>
  return <><Title>{query.data.status === 'REVERSED' ? 'Opération compensée' : 'Opération confirmée'}</Title>
    <div className="panel form-panel"><StepIndicator step={3}/><ReceiptView item={query.data} success/>
      <div className="inline-actions"><Link className="button" to="/app">Retour au tableau de bord</Link><Link to="/app/transactions">Voir l’historique</Link></div>
    </div></>
}
