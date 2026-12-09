import { zodResolver } from '@hookform/resolvers/zod'
import { useQueryClient } from '@tanstack/react-query'
import { ArrowRight, ShieldCheck } from 'lucide-react'
import { useState } from 'react'
import { useForm, type Path } from 'react-hook-form'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { z } from 'zod'
import { api, ApiError, type Person } from './api'
import { Brand, ErrorState, Scene } from './ui'

const loginFields = z.object({
  email: z.email('Adresse e-mail invalide.'),
  password: z.string().min(1, 'Saisissez votre mot de passe.'),
})
const registerFields = loginFields.extend({
  first_name: z.string().trim().min(1, 'Prénom obligatoire.').max(80),
  last_name: z.string().trim().min(1, 'Nom obligatoire.').max(80),
  phone: z.string().trim().min(8, 'Numéro de téléphone invalide.').max(32),
  password: z.string().min(8, 'Utilisez au moins 8 caractères.').max(128),
  confirmation: z.string(),
}).refine(values => values.password === values.confirmation, {path: ['confirmation'], message: 'Les mots de passe diffèrent.'})
type Fields = z.infer<typeof loginFields> & Partial<z.infer<typeof registerFields>>

export function Auth({register}: {register: boolean}) {
  const query = useQueryClient()
  const navigate = useNavigate()
  const location = useLocation()
  const [error, setError] = useState<unknown>()
  const form = useForm<Fields>({resolver: zodResolver(register ? registerFields : loginFields)})
  const fields: {name: Path<Fields>; label: string; type: string; auto: string}[] = [
    ...(register ? [
      {name: 'first_name' as const, label: 'Prénom', type: 'text', auto: 'given-name'},
      {name: 'last_name' as const, label: 'Nom', type: 'text', auto: 'family-name'},
    ] : []),
    {name: 'email', label: 'Adresse e-mail', type: 'email', auto: 'email'},
    ...(register ? [{name: 'phone' as const, label: 'Téléphone', type: 'tel', auto: 'tel'}] : []),
    {name: 'password', label: 'Mot de passe', type: 'password', auto: register ? 'new-password' : 'current-password'},
    ...(register ? [{name: 'confirmation' as const, label: 'Confirmer le mot de passe', type: 'password', auto: 'new-password'}] : []),
  ]
  async function submit(values: Fields) {
    setError(undefined)
    try {
      const person = await api<Person>(register ? '/auth/register/' : '/auth/login/', {method: 'POST', body: values})
      query.clear()
      query.setQueryData(['me'], person)
      const from = location.state?.from as string | undefined
      navigate(from && /^\/(app|admin-console|lab)(\/|$)/.test(from) ? from : '/app', {replace: true})
    } catch (problem) {
      setError(problem)
      if (problem instanceof ApiError) {
        for (const field of fields) {
          const message = problem.problem.fields?.[field.name]?.[0]
          if (message) form.setError(field.name, {message})
        }
      }
    }
  }
  return <div className="auth-layout"><aside><Brand/><div><ShieldCheck size={38}/><p>Votre espace<br/>de simulation.</p></div>
    <small>Aucun mouvement d’argent réel</small></aside>
    <main><Scene><div className="auth-card"><div className="mobile-brand"><Brand/></div>
      <h1>{register ? 'Créer un compte' : 'Connexion'}</h1>
      <p>{register ? 'Ouvrez votre portefeuille LedgerPay en quelques instants.' : 'Accédez à votre portefeuille LedgerPay.'}</p>
      <form className="form-stack" noValidate onSubmit={form.handleSubmit(submit)}>{fields.map(({name, label, type, auto}) =>
        <label className="field" key={name}><span>{label}</span><input type={type} autoComplete={auto} aria-invalid={!!form.formState.errors[name]} {...form.register(name)}/>
          {form.formState.errors[name] && <small className="negative">{form.formState.errors[name]?.message}</small>}</label>)}
        {!!error && <ErrorState error={error}/>}
        <button className="button" disabled={form.formState.isSubmitting}>{form.formState.isSubmitting ? 'Traitement…' : register ? 'Créer mon compte' : 'Me connecter'}<ArrowRight size={17}/></button>
      </form>
      <p className="auth-switch">{register ? 'Déjà inscrit ? ' : 'Première visite ? '}
        <Link to={register ? '/login' : '/register'} state={location.state}>{register ? 'Se connecter' : 'Créer un compte'}</Link></p>
    </div></Scene></main>
  </div>
}
