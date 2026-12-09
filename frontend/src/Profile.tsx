import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Copy } from 'lucide-react'
import { useEffect, useState, type FormEvent, type PropsWithChildren } from 'react'
import { useLocation } from 'react-router-dom'
import { api, type Person, type Wallet } from './api'
import { dateTime } from './format'
import { usePerson } from './shells'
import { EmptyState, ErrorState, PinInput, Skeleton, Title, Toast } from './ui'

function SettingsForm({children, title, id, action, onSave}: PropsWithChildren<{
  title: string; id?: string; action: string; onSave: (data: Record<string, string>) => Promise<void>
}>) {
  const [busy, setBusy] = useState(false)
  const [success, setSuccess] = useState(false)
  const [error, setError] = useState<unknown>()
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const fields = new FormData(form)
    setBusy(true); setSuccess(false); setError(undefined)
    for (const secret of form.querySelectorAll<HTMLInputElement>('input[type=password]')) secret.value = ''
    try {
      await onSave(Object.fromEntries([...fields].map(([name, value]) => [name, String(value)])))
      setSuccess(true)
    } catch (problem) { setError(problem) }
    finally { setBusy(false) }
  }
  return <section className="panel settings-panel" id={id}><h2>{title}</h2>
    <form className="form-stack" onSubmit={event => void save(event)}>{children}
      <label className="field"><span>Mot de passe actuel</span><input type="password" name="current_password" autoComplete="current-password" required maxLength={128}/></label>
      {!!error && <ErrorState error={error}/>}
      {success && <Toast>Modification enregistrée.</Toast>}
      <button className="button secondary" disabled={busy}>{busy ? 'Enregistrement…' : action}</button>
    </form></section>
}

type Session = {id: string; created_at: string; current: boolean}
export function Profile() {
  const {data: person} = usePerson()
  const cache = useQueryClient()
  const {hash} = useLocation()
  const wallet = useQuery({queryKey:['wallet'], queryFn: () => api<Wallet>('/wallet/')})
  const sessions = useQuery({queryKey:['sessions'], queryFn: () => api<Session[]>('/me/sessions/')})
  const [error, setError] = useState<unknown>()
  const [copied, setCopied] = useState(false)
  const [deleting, setDeleting] = useState<string>()
  useEffect(() => {
    if (hash === '#pin') document.getElementById('pin')?.scrollIntoView({block:'start'})
  }, [hash])
  if (!person) return <Skeleton/>
  async function revoke(id: string) {
    setDeleting(id); setError(undefined)
    try {
      await api('/me/sessions/' + id + '/', {method:'DELETE'})
      await cache.invalidateQueries({queryKey:['sessions']})
    } catch (problem) { setError(problem) }
    finally { setDeleting(undefined) }
  }
  return <><Title description="Gérez vos coordonnées et les accès à votre portefeuille.">Profil et sécurité</Title>
    <div className="settings-grid">
      <SettingsForm title="Informations personnelles" action="Enregistrer le profil" onSave={async fields => {
        const updated = await api<Person>('/me/', {method:'PATCH', body:fields})
        cache.setQueryData(['me'], updated)
      }}>
        <label className="field"><span>Prénom</span><input name="first_name" defaultValue={person.first_name} required maxLength={80}/></label>
        <label className="field"><span>Nom</span><input name="last_name" defaultValue={person.last_name} required maxLength={80}/></label>
        <label className="field"><span>Adresse e-mail</span><input name="email" type="email" defaultValue={person.email} required/></label>
        <label className="field"><span>Téléphone</span><input name="phone" type="tel" defaultValue={person.phone || ''} required/></label>
      </SettingsForm>
      <div className="settings-stack">
        <SettingsForm title={person.pin_set ? 'Modifier le code PIN' : 'Configurer le code PIN'} id="pin" action="Enregistrer le PIN"
          onSave={async fields => {await api('/me/pin/', {method:'POST', body:fields}); await cache.invalidateQueries({queryKey:['me']})}}>
          <PinInput name="pin"/>
        </SettingsForm>
        <SettingsForm title="Mot de passe" action="Changer le mot de passe" onSave={async fields => {
          await api('/me/password/', {method:'POST', body:fields})
          await cache.invalidateQueries({queryKey:['sessions']})
        }}>
          <label className="field"><span>Nouveau mot de passe</span><input type="password" name="password" autoComplete="new-password" required minLength={8} maxLength={128}/></label>
        </SettingsForm>
      </div>
      <section className="panel settings-panel"><h2>Identifiant Wallet</h2>
        {wallet.isPending ? <Skeleton/> : wallet.isError ? <ErrorState error={wallet.error}/> :
          <><p className="identifier">{wallet.data.id}</p><button className="button secondary" onClick={() => void navigator.clipboard.writeText(wallet.data.id)
            .then(() => setCopied(true)).catch(setError)}><Copy size={16}/> Copier</button>{copied && <Toast>Identifiant copié.</Toast>}</>}
      </section>
      <section className="panel settings-panel"><h2>Sessions actives</h2>
        {!!error && <ErrorState error={error}/>}
        {sessions.isPending ? <Skeleton/> : sessions.isError ? <ErrorState error={sessions.error}/> :
          sessions.data.length ? <ul className="session-list">{sessions.data.map(session => <li key={session.id}>
            <div><strong>{session.current ? 'Cette session' : 'Autre session'}</strong><small>{dateTime(session.created_at)}</small></div>
            {!session.current && <button className="button secondary compact" disabled={!!deleting} onClick={() => void revoke(session.id)}>Révoquer</button>}
          </li>)}</ul> : <EmptyState title="Aucune session enregistrée"/>}
      </section>
    </div></>
}
