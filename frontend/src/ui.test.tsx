import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import { operationKey } from './api'
import { dateTime, money } from './format'
import { AmountInput, BalanceCard, PinInput, StatusBadge } from './ui'

afterEach(() => {cleanup(); sessionStorage.clear()})

describe('LedgerPay UI', () => {
  it('formats rounds-free XAF and displays the Douala time', () => {
    expect(money(12_500).replace(/\s/g, ' ')).toBe('12 500 FCFA')
    expect(dateTime('2026-12-08T09:15:00Z')).toContain('10:15')
  })

  it('keeps an idempotency key for retries and generates a new key for another draft', () => {
    const key = operationKey('first')
    expect(operationKey('first')).toBe(key)
    expect(operationKey('second')).not.toBe(key)
  })

  it('hides the balance visually and from assistive technology', () => {
    render(<MemoryRouter><BalanceCard balance={509} id="wallet-abcdef"/></MemoryRouter>)
    expect(screen.getAllByText('509', {exact:false})).toHaveLength(2)
    fireEvent.click(screen.getByRole('button', {name:'Masquer'}))
    expect(screen.queryByText('509', {exact:false})).not.toBeInTheDocument()
    expect(screen.getByRole('button', {name:'Afficher'})).toBeVisible()
  })

  it('uses labeled inputs and textual status', () => {
    render(<><AmountInput minimum={1} maximum={5000}/><PinInput name="pin"/><StatusBadge status="FAILED"/></>)
    expect(screen.getByRole('spinbutton', {name:/Montant/})).toHaveAttribute('step', '1')
    expect(screen.getByLabelText('Code PIN')).toHaveAttribute('type', 'password')
    expect(screen.getByText('Refusée')).toBeVisible()
  })
})
