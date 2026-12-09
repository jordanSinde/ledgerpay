import type { Kind, Status } from './api'

const number = new Intl.NumberFormat('fr-FR', {maximumFractionDigits: 0})
const date = new Intl.DateTimeFormat('fr-FR', {dateStyle: 'medium', timeStyle: 'short', timeZone: import.meta.env.VITE_TIME_ZONE || 'Africa/Douala'})
export const integer = (value: number) => number.format(value)
export const money = (value: number) => integer(value) + ' FCFA'
export const dateTime = (value: string) => date.format(new Date(value))
export const types: Record<Kind, string> = {DEPOSIT:'Dépôt', TRANSFER:'Transfert', WITHDRAW:'Retrait', REVERSAL:'Compensation'}
export const statuses: Record<Status, string> = {PENDING:'À confirmer', SUCCEEDED:'Réussie', FAILED:'Refusée', REVERSED:'Compensée'}
export const messages: Record<string, string> = {
  insufficient_funds: 'Le solde disponible est insuffisant.',
  wallet_unavailable: 'Ce portefeuille est indisponible.',
  recipient_unavailable: 'Ce bénéficiaire est indisponible.',
  balance_limit: 'Le solde dépasserait la limite autorisée.',
  amount_out_of_range: 'Le montant dépasse les limites autorisées.',
}
