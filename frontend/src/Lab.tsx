import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { FlaskConical } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api, ApiError, type Page } from './api'
import { dateTime, money } from './format'
import { DataTable, EmptyState, ErrorState, Pagination, Skeleton, Title } from './ui'

const scenarios = {
  double_spend: ['Double dépense', 'Des demandes concurrentes utilisent le même solde disponible.'],
  idempotency: ['Idempotence', 'Cinq demandes réutilisent la même opération et la même clé.'],
  rollback: ['Rollback', 'Une interruption survient juste après la première écriture.'],
  reversal: ['Compensation', 'Le moteur inverse les écritures puis refuse une seconde compensation.'],
  reconciliation: ['Réconciliation', 'Le contrôle compare les projections au journal avant et après un écart isolé.'],
}
const checks: Record<string, string> = {
  expected_successes:'Nombre de réussites attendu', nonnegative_balance:'Solde final conforme',
  journal_count:'Nombre de journaux conforme', same_reference:'Même référence pour tous les rejouements',
  single_debit:'Un seul débit', rollback:'Aucun mouvement partiel', single_reversal:'Une seule compensation',
  restored_balance:'Solde restauré', projection_detected:'Écart détecté', no_repair:'Projection inchangée par le contrôle',
  baseline:'État initial cohérent', balanced:'Débits et crédits équilibrés', no_technical_errors:'Aucune erreur technique',
}
type LabResult = {
  passed?: boolean; message?: string; duration_ms?: number; requests?: number; succeeded?: number; refused?: number
  errors?: number; initial_balance?: number; final_balance?: number; journals?: number; debit?: number; credit?: number
  checks?: Record<string, boolean>; results?: {status: string; code?: string; reference?: string; duration_ms?: number; anomalies?: number}[]
}
type Run = {id: string; scenario: keyof typeof scenarios; created_at: string; status: string; result: LabResult}
const labels: Record<string, string> = {
  queued:'En attente du worker', running:'En cours', failed:'Interrompu', completed:'Terminé',
  SUCCEEDED:'Réussite', FAILED:'Refus', ERROR:'Erreur technique', ROLLED_BACK:'Annulé', CHECKED:'Contrôlé',
}

export function Lab() {
  const cache = useQueryClient()
  const [params, setParams] = useSearchParams()
  const [scenario, setScenario] = useState<keyof typeof scenarios>('double_spend')
  const id = params.get('run')
  const list = useQuery({queryKey:['lab', params.get('page') || '1'], queryFn: () => api<Page<Run>>('/lab/runs/?page=' + (params.get('page') || '1')), retry:false})
  const run = useQuery({queryKey:['lab-result', id], enabled:!!id, queryFn: () => api<Run>('/lab/runs/' + id + '/'),
    refetchInterval: query => ['queued', 'running'].includes(query.state.data?.status || '') ? 1200 : false})
  const launch = useMutation({mutationFn: (body: Record<string, number | string>) => api<Run>('/lab/runs/', {method:'POST', body}),
    onSuccess: item => {setParams({run:item.id}); void cache.invalidateQueries({queryKey:['lab']})}})
  const result = run.data?.result
  const disabled = list.error instanceof ApiError && list.error.problem.code === 'lab_disabled'
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const body: Record<string, number | string> = {scenario}
    for (const [key, value] of new FormData(event.currentTarget)) body[key] = Number(value)
    launch.mutate(body)
  }
  return <><Title description="Exécutez les services financiers sur une base PostgreSQL isolée.">Laboratoire d’intégrité</Title>
    {disabled ? <ErrorState error={list.error} retry={() => void list.refetch()}/> : <section className="panel settings-panel">
      <form className="form-stack lab-form" onSubmit={submit}>
        <label className="field"><span>Scénario</span><select value={scenario} onChange={event => setScenario(event.target.value as keyof typeof scenarios)}>
          {Object.entries(scenarios).map(([key, [name]]) => <option key={key} value={key}>{name}</option>)}</select></label>
        <p>{scenarios[scenario][1]}</p>
        {scenario === 'double_spend' && <div className="lab-parameters">
          <label className="field"><span>Solde initial (FCFA)</span><input name="balance" type="number" min="1" max="1000000" defaultValue="100000" required/></label>
          <label className="field"><span>Demandes</span><input name="requests" type="number" min="1" max="100" defaultValue="10" required/></label>
          <label className="field"><span>Montant (FCFA)</span><input name="amount" type="number" min="1" max="1000000" defaultValue="30000" required/></label>
        </div>}
        {launch.error && <ErrorState error={launch.error}/>}
        <button className="button" disabled={launch.isPending || ['running','queued'].includes(run.data?.status || '')}><FlaskConical size={17}/> Lancer le scénario</button>
      </form>
    </section>}
    {id && run.isPending && <Skeleton/>}
    {run.isError && <ErrorState error={run.error} retry={() => void run.refetch()}/>}
    {run.data && <section className="panel settings-panel"><h2>{scenarios[run.data.scenario][0]}</h2>
      <p role="status">{labels[run.data.status]}{result?.passed === undefined ? '' : result.passed ? ' · Invariants vérifiés' : ' · Invariants en échec'}</p>
      {result?.message && <p className="error">{result.message}</p>}
      {result?.duration_ms !== undefined && <><dl className="details"><div><dt>Durée</dt><dd>{result.duration_ms} ms</dd></div>
        <div><dt>Demandes</dt><dd>{result.requests} · {result.succeeded} réussite(s) · {result.refused} refus · {result.errors} erreur(s)</dd></div>
        <div><dt>Solde initial → final</dt><dd>{money(result.initial_balance ?? 0)} → {money(result.final_balance ?? 0)}</dd></div>
        <div><dt>Journaux</dt><dd>{result.journals}</dd></div><div><dt>Débit / Crédit</dt><dd>{money(result.debit ?? 0)} / {money(result.credit ?? 0)}</dd></div></dl>
        <ul className="lab-checks">{Object.entries(result.checks || {}).map(([key, valid]) =>
          <li key={key}>{valid ? '✓' : '✕'} {checks[key] || key}</li>)}</ul>
        <DataTable headings={['Résultat', 'Détail', 'Durée']}>{result.results?.map((row, index) =>
          <tr key={index}><th scope="row">{labels[row.status] || row.status}</th><td>{row.code || row.reference || (row.anomalies !== undefined ? row.anomalies + ' anomalie(s)' : '—')}</td>
            <td>{row.duration_ms === undefined ? '—' : row.duration_ms + ' ms'}</td></tr>)}</DataTable></>}
    </section>}
    {!disabled && <section className="panel"><div className="section-heading"><h2>Exécutions précédentes</h2>
      <button className="text-button" onClick={() => void list.refetch()}>Actualiser</button></div>
      {list.isPending ? <Skeleton/> : list.isError ? <ErrorState error={list.error}/> : list.data.results.length ?
        <><DataTable headings={['Scénario', 'Date', 'Statut']}>{list.data.results.map(item => <tr key={item.id}>
          <th scope="row"><button className="text-button" onClick={() => { const next = new URLSearchParams(params); next.set('run', item.id); setParams(next) }}>
            {scenarios[item.scenario][0]}</button></th><td>{dateTime(item.created_at)}</td><td>{item.id === run.data?.id ? labels[run.data.status] : labels[item.status]}</td></tr>)}</DataTable>
          <Pagination page={list.data}/></> : <EmptyState title="Aucun scénario exécuté"/>}
    </section>}
  </>
}
