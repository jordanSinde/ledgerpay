import { ArrowDownLeft, ArrowLeftRight, ArrowRight, ArrowUpRight, Check, Layers3, ReceiptText, ShieldCheck, Wallet } from 'lucide-react'
import { motion, useReducedMotion } from 'motion/react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { money } from './format'
import { Brand, MoneyText } from './ui'

const steps = [
  {icon: Wallet, title: 'Ouvrez un portefeuille', text: 'Votre portefeuille en FCFA démarre à zéro. Configurez un code PIN pour autoriser les opérations.'},
  {icon: ArrowLeftRight, title: 'Faites circuler les fonds', text: 'Simulez un dépôt, un retrait ou un transfert vers un autre portefeuille LedgerPay.'},
  {icon: ReceiptText, title: 'Retrouvez la trace', text: 'Consultez le détail de chaque mouvement, son solde historique et son reçu PDF.'},
]
const previews = [
  {name: 'Dépôt', icon: ArrowDownLeft, amount: 25_000, counterparty: 'Compte de simulation'},
  {name: 'Transfert', icon: ArrowLeftRight, amount: -12_500, counterparty: 'Camille M.'},
  {name: 'Retrait', icon: ArrowUpRight, amount: -8_000, counterparty: 'Compte de simulation'},
]

export function Landing() {
  const [index, setIndex] = useState(0)
  const reduced = useReducedMotion()
  const preview = previews[index]
  const movement = (delay: number) => ({
    initial: reduced ? false : {opacity: 0, y: 9}, animate: {opacity: 1, y: 0},
    transition: {duration: .24, delay: reduced ? 0 : delay},
  })
  const reveal = {
    initial: reduced ? false as const : {opacity: 0, y: 8},
    whileInView: {opacity: 1, y: 0},
    viewport: {once:true, amount:.2},
    transition: {duration: .22},
  }
  return <div className="landing">
    <header className="landing-nav"><div className="landing-inner nav-inner"><Brand/>
      <nav aria-label="Navigation publique"><a className="guide-link" href="#fonctionnement">Fonctionnement</a>
        <Link to="/login">Connexion</Link><Link className="button accent compact" to="/register">Créer un compte <ArrowRight size={16}/></Link></nav></div></header>
    <main>
      <section className="hero landing-inner">
        <motion.div className="hero-copy" {...movement(0)}>
          <p className="eyebrow"><span/> PORTEFEUILLE DE SIMULATION</p>
          <h1>Les FCFA,<br/>en <em>pratique.</em></h1>
          <p className="hero-subtitle">Déposez, transférez et retirez des FCFA fictifs dans un portefeuille qui garde la trace de chaque mouvement.</p>
          <div className="hero-actions"><Link className="button accent" to="/register">Ouvrir mon portefeuille <ArrowRight size={18}/></Link></div>
          <span className="hero-note"><ShieldCheck size={17}/> Aucun mouvement d’argent réel</span>
        </motion.div>
        <motion.div className="product-stage" {...movement(.09)}>
          <div className="stage-lines" aria-hidden><i/><i/><i/><i/></div>
          <div className="demo-wallet" data-ui>
            <div className="demo-header"><span><Layers3 size={20}/> Mon portefeuille</span><span>Aperçu</span></div>
            <div className="demo-balance"><span>Solde après l’opération</span>
              <strong aria-live="polite"><MoneyText value={125_000 + preview.amount}/></strong>
              <div><span>FCFA · XAF</span><span>SIMULATION</span></div></div>
            <div className="demo-tabs" aria-label="Choisir une opération à prévisualiser">
              {previews.map(({name, icon: Icon}, position) => <button key={name} aria-pressed={index === position}
                onClick={() => setIndex(position)}><Icon size={17}/>{name}</button>)}
            </div>
            <div className="demo-entry"><div className="demo-entry-icon"><preview.icon size={19}/></div><div><strong>{preview.name}</strong><small>{preview.counterparty}</small></div>
              <b className={preview.amount > 0 ? 'positive' : ''}>{preview.amount > 0 ? '+' : ''}{money(preview.amount)}</b></div>
          </div>
          <div className="demo-receipt" data-ui><span className="mini-check"><Check size={18}/></span><div><strong>Reçu de l’opération</strong>
            <small>Exemple de confirmation</small></div><ReceiptText size={22}/></div>
        </motion.div>
      </section>
      <section className="how" id="fonctionnement"><div className="landing-inner how-inner">
        <div><p className="eyebrow"><span/> LE PARCOURS</p><h2>Du solde<br/>au reçu.</h2></div>
        <div className="how-list">{steps.map(({icon: Icon, title, text}) => <motion.article key={title} {...reveal}>
          <Icon size={22}/><div><h3>{title}</h3><p>{text}</p></div></motion.article>)}</div>
      </div></section>
      <motion.section className="landing-inner bottom-cta" {...reveal}><h2>Prêt à simuler un transfert&nbsp;?</h2>
        <Link className="button accent" to="/register">Créer un compte <ArrowRight size={17}/></Link></motion.section>
    </main>
    <footer className="landing-footer"><div className="landing-inner"><Brand/><span>Portefeuille de simulation · XAF</span></div></footer>
  </div>
}
