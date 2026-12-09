import * as Dialog from '@radix-ui/react-dialog'
import { ArrowDownLeft, ArrowLeftRight, ArrowUpRight, Check, ChevronLeft, ChevronRight, CircleAlert, Layers3, ReceiptText, Wallet } from 'lucide-react'
import { motion, useReducedMotion } from 'motion/react'
import { useEffect, useRef, useState, type InputHTMLAttributes, type PropsWithChildren, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ApiError, apiPath, type Movement, type Page, type Status } from './api'
import { dateTime, integer, messages, money, statuses, types } from './format'

export function Brand() {
  return <Link className="brand" to="/" aria-label="LedgerPay, accueil"><span className="brand-mark"><Layers3 size={19} /></span>LedgerPay</Link>
}

export function Scene({children}: PropsWithChildren) {
  const reduced = useReducedMotion()
  return <motion.div initial={reduced ? false : {opacity: 0, y: 8}} animate={{opacity: 1, y: 0}} transition={{duration: .21}}>{children}</motion.div>
}

export function Title({children, description, action}: PropsWithChildren<{description?: string; action?: ReactNode}>) {
  return <div className="page-title"><div><h1 tabIndex={-1}>{children}</h1>{description && <p>{description}</p>}</div>{action}</div>
}

export function MoneyText({value}: {value: number}) {
  return <span className="amount">{integer(value)} <small>FCFA</small></span>
}

export function BalanceCard({balance, id}: {balance: number; id: string}) {
  const [hidden, setHidden] = useState(false)
  const [display, setDisplay] = useState(balance)
  const previous = useRef(balance)
  const reduced = useReducedMotion()
  useEffect(() => {
    const from = previous.current
    previous.current = balance
    if (hidden || reduced || balance === from) {
      setDisplay(balance)
      return
    }
    const start = performance.now()
    let frame = requestAnimationFrame(tick)
    function tick(now: number) {
      const progress = Math.min((now - start) / 360, 1)
      setDisplay(Math.round(from + (balance - from) * (1 - (1 - progress) ** 3)))
      if (progress < 1) frame = requestAnimationFrame(tick)
    }
    return () => cancelAnimationFrame(frame)
  }, [balance, hidden, reduced])
  return <section className="balance-panel">
    <div className="balance-top"><span><Wallet size={16} /> Solde disponible</span><button className="on-dark" onClick={() => setHidden(!hidden)}>{hidden ? 'Afficher' : 'Masquer'}</button></div>
    {hidden ? <strong className="balance-value">••••••</strong> :
      <><strong className="balance-value" aria-hidden><MoneyText value={display} /></strong><span className="sr-only">{money(balance)}</span></>}
    <div className="balance-foot"><span>Portefeuille XAF</span><Link to="/app/profile" aria-label="Identifiant complet du portefeuille">•••• {id.slice(-6).toUpperCase()}</Link></div>
  </section>
}

export const operationIcons = {DEPOSIT:ArrowDownLeft, TRANSFER:ArrowLeftRight, WITHDRAW:ArrowUpRight, REVERSAL:ArrowLeftRight}

export function StatusBadge({status}: {status: Status}) {
  return <span className={'status ' + status.toLowerCase()}>{status === 'SUCCEEDED' ? <Check size={13}/> : status === 'FAILED' ? <CircleAlert size={13}/> : <span aria-hidden>•</span>}{statuses[status]}</span>
}

export function Skeleton() {
  return <div className="skeleton-group" role="status" aria-label="Chargement"><div /><div /><div /></div>
}

export function EmptyState({children, title = 'Aucun résultat'}: PropsWithChildren<{title?: string}>) {
  return <div className="empty"><ReceiptText size={24}/><strong>{title}</strong>{children}</div>
}

export function ErrorState({error, retry}: {error: unknown; retry?: () => void}) {
  return <div className="error" role="alert"><CircleAlert size={18}/><div>
    {error instanceof Error ? error.message : 'Une erreur est survenue.'}
    {error instanceof ApiError && error.problem.fields && <ul>{Object.entries(error.problem.fields).map(([key, values]) =>
      <li key={key}>{Array.isArray(values) ? values.join(' ') : String(values)}</li>)}</ul>}
    {retry && <button className="text-button" onClick={retry}>Réessayer</button>}
  </div></div>
}

export function Toast({children}: PropsWithChildren) {
  return <p className="toast" role="status"><Check size={16}/>{children}</p>
}

export function StepIndicator({step}: {step: number}) {
  return <ol className="steps">{['Saisie', 'Confirmation', 'Reçu'].map((label, index) =>
    <li key={label} aria-current={step === index + 1 ? 'step' : undefined}>
      <span>{index + 1 < step ? <Check size={14}/> : index + 1}</span>{label}
    </li>)}</ol>
}

export function PinInput(props: InputHTMLAttributes<HTMLInputElement>) {
  return <label className="field"><span>Code PIN</span><input {...props} type="password" inputMode="numeric"
    pattern="[0-9]{6}" maxLength={6} autoComplete="off" required placeholder="6 chiffres"/></label>
}

export function AmountInput({minimum, maximum, ...props}: InputHTMLAttributes<HTMLInputElement> & {minimum: number; maximum: number}) {
  return <label className="field"><span>Montant</span><div className="amount-input"><input {...props} type="number"
    inputMode="numeric" min={minimum} max={maximum} step="1" required placeholder="0"/><span>FCFA</span></div>
    <small>{money(minimum)} à {money(maximum)}</small></label>
}

export function TransactionRow({item, prefix = '/app/transactions/'}: {item: Movement; prefix?: string}) {
  const Icon = operationIcons[item.kind]
  const delta = item.after === null || item.before === null ? null : item.after - item.before
  return <tr><th scope="row"><Link className="table-person" to={prefix + item.id}><Icon size={17}/><span>{types[item.kind]}
    <small>{item.counterparty}</small></span></Link></th><td>{dateTime(item.completed_at || item.created_at)}</td>
    <td><StatusBadge status={item.status}/></td><td className={'numeric ' + (delta !== null && delta > 0 ? 'positive' : '')}>
      {delta !== null && delta > 0 ? '+' : ''}<MoneyText value={delta ?? item.amount}/></td></tr>
}

export function DataTable({headings, children}: PropsWithChildren<{headings: string[]}>) {
  return <div className="table-scroll" role="region" aria-label={headings.join(', ')} tabIndex={0}>
    <table><thead><tr>{headings.map(heading => <th key={heading} scope="col">{heading}</th>)}</tr></thead>
      <tbody>{children}</tbody></table></div>
}

export function MovementTable({rows, prefix}: {rows: Movement[]; prefix?: string}) {
  return <DataTable headings={['Opération', 'Date', 'Statut', 'Montant']}>{rows.map(item =>
    <TransactionRow key={item.id} item={item} prefix={prefix}/>)}</DataTable>
}

export function Pagination({page}: {page: Page<unknown>}) {
  const [params, setParams] = useSearchParams()
  const current = Number(params.get('page') || 1)
  function change(offset: number) {
    const next = new URLSearchParams(params)
    next.set('page', String(current + offset))
    setParams(next)
  }
  return <div className="pagination">
    <span>{page.count} résultat{page.count !== 1 ? 's' : ''} · Page {current}</span>
    <div><button className="icon-button" aria-label="Page précédente" disabled={!page.previous} onClick={() => change(-1)}><ChevronLeft size={16}/></button>
      <button className="icon-button" aria-label="Page suivante" disabled={!page.next} onClick={() => change(1)}><ChevronRight size={16}/></button></div>
  </div>
}

export function ConfirmationDialog({label, title, children}: PropsWithChildren<{label: string; title: string}>) {
  return <Dialog.Root><Dialog.Trigger asChild><button className="button secondary">{label}</button></Dialog.Trigger>
    <Dialog.Portal><Dialog.Overlay className="dialog-overlay"/><Dialog.Content className="dialog-content">
      <Dialog.Title>{title}</Dialog.Title><Dialog.Description>Confirmez en indiquant le motif de l’action.</Dialog.Description>
      {children}<Dialog.Close asChild><button className="button secondary">Fermer</button></Dialog.Close>
    </Dialog.Content></Dialog.Portal></Dialog.Root>
}

export function ReceiptView({item, success = false}: {item: Movement; success?: boolean}) {
  return <div className="receipt-view">
    <div className="receipt-heading">{success && <motion.span className="receipt-check" initial={{opacity: 0}}
      animate={{opacity: 1}} transition={{duration: .35}}><Check size={23}/></motion.span>}
      <span>{types[item.kind]}</span><strong><MoneyText value={item.amount}/></strong><StatusBadge status={item.status}/></div>
    <dl className="details">
      <div><dt>Référence</dt><dd className="identifier">{item.reference}</dd></div>
      <div><dt>Contrepartie</dt><dd>{item.counterparty}</dd></div>
      <div><dt>Frais</dt><dd>{money(item.fee)}</dd></div>
      <div><dt>Créée le</dt><dd>{dateTime(item.created_at)}</dd></div>
      {item.completed_at && <div><dt>Traitée le</dt><dd>{dateTime(item.completed_at)}</dd></div>}
      {item.note && <div><dt>Motif</dt><dd>{item.note}</dd></div>}
      {item.before !== null && <div><dt>Solde avant l’opération</dt><dd>{money(item.before)}</dd></div>}
      {item.after !== null && <div><dt>Solde après l’opération</dt><dd>{money(item.after)}</dd></div>}
    </dl>
    {item.failure && <p className="error" role="alert">{messages[item.failure] || 'Opération refusée.'}</p>}
    {item.original_id && <Link to={'/app/transactions/' + item.original_id}>Voir l’opération originale</Link>}
    {item.reversal_id && <Link to={'/app/transactions/' + item.reversal_id}>Voir la compensation</Link>}
    {item.after !== null && <a className="button secondary" href={apiPath('/transactions/' + item.id + '/receipt/')}><ReceiptText size={17}/>Télécharger le reçu</a>}
    <p className="fine-print">Simulation — aucun mouvement d’argent réel.</p>
  </div>
}

export function ChartTooltip({active, label, payload}: {active?: boolean; label?: string | number; payload?: readonly {name?: string | number; value?: unknown}[]}) {
  return active && payload?.length ? <div className="chart-tooltip"><strong>{label}</strong>
    {payload.map(entry => <div key={entry.name}>{entry.name} · {money(Number(entry.value))}</div>)}</div> : null
}
