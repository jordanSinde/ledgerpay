import { expect, test, type Page } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { randomInt, randomUUID } from 'node:crypto'
import process from 'node:process'

const pass = 'Circuit-Prairie-928!'
const pin = '963580'
const makeEmail = () => `qa-${randomUUID()}@example.test`
const backend = (args: string[], database = process.env.E2E_DATABASE_URL!) => execFileSync(
  process.env.E2E_PYTHON || '.venv/bin/python', ['manage.py', ...args],
  {cwd:'../backend', env:{...process.env, DATABASE_URL:database, SECRET_KEY:'ledgerpay-playwright-local'}, encoding:'utf8'},
)

async function signup(page: Page, email = makeEmail()) {
  await page.goto('/register')
  await page.getByLabel('Prénom').fill('Camille')
  await page.getByLabel('Nom', {exact:true}).fill('Vérification')
  await page.getByLabel('Adresse e-mail').fill(email)
  await page.getByLabel('Téléphone').fill('+237' + randomInt(610_000_000, 699_999_999))
  await page.getByLabel('Mot de passe', {exact:true}).fill(pass)
  await page.getByLabel('Confirmer le mot de passe').fill(pass)
  await page.getByRole('button', {name:'Créer mon compte'}).click()
  await expect(page.getByRole('heading', {name:'Tableau de bord'})).toBeVisible()
}
async function setPin(page: Page) {
  await page.getByRole('link', {name:'Configurer le PIN'}).click()
  const section = page.locator('#pin')
  await section.getByLabel('Code PIN').fill(pin)
  await section.getByLabel('Mot de passe actuel').fill(pass)
  await section.getByRole('button', {name:'Enregistrer le PIN'}).click()
  await expect(section.getByRole('status')).toContainText('Modification enregistrée')
}
async function confirm(page: Page) {
  await page.getByRole('button', {name:'Voir le récapitulatif'}).click()
  await page.getByLabel('Code PIN').fill(pin)
  await page.getByRole('button', {name:'Confirmer avec mon PIN'}).click()
}
async function deposit(page: Page, amount: string) {
  await page.goto('/app/deposit')
  await page.getByLabel(/Montant/).fill(amount)
  await confirm(page)
  await expect(page.getByRole('heading', {name:'Opération confirmée'})).toBeVisible()
}

test('inscription, PIN, dépôt, transfert, retrait, historique et reçus', async ({page, browser}) => {
  const other = await browser.newContext()
  const target = await other.newPage()
  const email = makeEmail()
  await signup(target, email)
  await signup(page)
  await setPin(page)
  await deposit(page, '10000')
  const download = page.waitForEvent('download')
  await page.getByRole('link', {name:'Télécharger le reçu'}).click()
  expect((await download).suggestedFilename()).toMatch(/ledgerpay-.*\.pdf/)
  await page.goto('/app/transfer')
  await page.getByLabel('Bénéficiaire').fill(email)
  await page.getByRole('button', {name:'Vérifier le bénéficiaire'}).click()
  await expect(page.getByText('Camille V.')).toBeVisible()
  await page.getByLabel(/Montant/).fill('2250')
  await confirm(page)
  await expect(page.getByRole('heading', {name:'Opération confirmée'})).toBeVisible()
  await page.goto('/app/withdraw')
  await page.getByLabel(/Montant/).fill('750')
  await confirm(page)
  await expect(page.getByRole('heading', {name:'Opération confirmée'})).toBeVisible()
  await expect(page.getByText('7 000 FCFA')).toBeVisible()
  await page.getByRole('link', {name:'Voir l’historique'}).click()
  await expect(page.getByRole('row')).toHaveCount(4)
  await page.getByLabel('Type').selectOption('TRANSFER')
  await page.getByRole('button', {name:'Filtrer'}).click()
  await expect(page).toHaveURL(/kind=TRANSFER/)
  await expect(page.getByRole('row')).toHaveCount(2)
  await page.goto('/app/beneficiaries')
  await page.getByRole('button', {name:'Ajouter aux favoris'}).click()
  await expect(page.getByRole('button', {name:'Retirer des favoris'})).toHaveCount(2)
  await other.close()
})

test('refus pour solde insuffisant et récupération après perte de réponse', async ({page}) => {
  await signup(page)
  await setPin(page)
  await page.goto('/app/withdraw')
  await page.getByLabel(/Montant/).fill('1000')
  await confirm(page)
  await expect(page.getByRole('alert')).toContainText('solde disponible est insuffisant')
  let committed = false
  await page.route('**/api/v1/operations/*/confirm/', async route => {
    const response = await route.fetch()
    committed = response.ok()
    await route.abort('timedout')
  })
  await deposit(page, '1000')
  expect(committed).toBe(true)
  await page.goto('/app/transactions')
  await expect(page.getByRole('row')).toHaveCount(3)
  await expect(page.getByText('Réussie', {exact:true})).toHaveCount(1)
})

test('permission admin, compensation et rapprochement', async ({page}) => {
  const email = makeEmail()
  await signup(page, email)
  await page.goto('/admin-console')
  await expect(page.getByRole('heading', {name:'Accès refusé'})).toBeVisible()
  await page.goto('/app/profile')
  await setPinFromProfile(page)
  await deposit(page, '4000')
  const id = page.url().split('/').at(-2)
  backend(['shell', '-c', `from core.models import User; from django.contrib.auth.models import Permission; user=User.objects.get(email='${email}'); user.user_permissions.add(*Permission.objects.filter(codename__in=['view_financial_data','reverse_transaction','run_reconciliation','use_lab']))`])
  await page.goto('/admin-console/transactions/' + id)
  await page.getByRole('button', {name:'Compenser', exact:true}).click()
  await page.getByLabel('Motif').fill('Correction E2E')
  await page.getByLabel('Mot de passe actuel').fill(pass)
  await page.getByRole('button', {name:'Confirmer la compensation'}).click()
  await expect(page.getByText('Compensation enregistrée.')).toBeVisible()
  await page.getByRole('button', {name:'Fermer', exact:true}).click()
  await expect(page.getByRole('link', {name:'Voir la compensation'})).toBeVisible()
  await page.goto('/admin-console/reconciliation')
  await page.getByRole('button', {name:'Exécuter un contrôle'}).click()
  await expect(page.getByRole('cell', {name:'Aucune'}).first()).toBeVisible()
})

async function setPinFromProfile(page: Page) {
  const section = page.locator('#pin')
  await section.getByLabel('Code PIN').fill(pin)
  await section.getByLabel('Mot de passe actuel').fill(pass)
  await section.getByRole('button', {name:'Enregistrer le PIN'}).click()
  await expect(section.getByRole('status')).toContainText('Modification enregistrée')
}

test('cinq scénarios sandbox et isolation des soldes principaux', async ({page}) => {
  const sandbox = process.env.E2E_LAB_DATABASE_URL
  test.skip(!sandbox, 'Une base sandbox E2E distincte doit être fournie')
  test.setTimeout(100_000)
  backend(['migrate', '--noinput'], sandbox)
  const email = makeEmail()
  await signup(page, email)
  const before = backend(['shell', '-c', 'from core.models import Account, Journal; print(list(Account.objects.values_list("balance", flat=True)), Journal.objects.count())'])
  backend(['shell', '-c', `from core.models import User; from django.contrib.auth.models import Permission; User.objects.get(email='${email}').user_permissions.add(Permission.objects.get(codename='use_lab'))`])
  await page.goto('/lab')
  for (const scenario of ['double_spend', 'idempotency', 'rollback', 'reversal', 'reconciliation']) {
    await page.getByLabel('Scénario').selectOption(scenario)
    const queued = page.waitForResponse(response => response.url().endsWith('/api/v1/lab/runs/') && response.request().method() === 'POST')
    await page.getByRole('button', {name:'Lancer le scénario'}).click()
    expect((await queued).status()).toBe(202)
    execFileSync(process.env.E2E_PYTHON || '.venv/bin/python', ['manage.py', 'process_lab'], {cwd:'../backend',
      env:{...process.env, DATABASE_URL:process.env.E2E_DATABASE_URL!, SECRET_KEY:'ledgerpay-playwright-local',
        ENABLE_LAB:'true', LAB_DATABASE_URL:sandbox}})
    await expect(page.getByText('Terminé · Invariants vérifiés')).toBeVisible()
    if (scenario === 'double_spend') await expect(page.getByText('10 · 3 réussite(s) · 7 refus · 0 erreur(s)')).toBeVisible()
  }
  const after = backend(['shell', '-c', 'from core.models import Account, Journal; print(list(Account.objects.values_list("balance", flat=True)), Journal.objects.count())'])
  expect(after).toBe(before)
})

test('largeurs 360, 768, 1280, 1440 et réduction des animations', async ({page}) => {
  await page.emulateMedia({reducedMotion:'reduce'})
  for (const width of [360, 768, 1280, 1440]) {
    await page.setViewportSize({width, height:900})
    await page.goto('/')
    await expect(page.getByRole('heading', {name:/Les FCFA/})).toBeVisible()
    const fits = await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)
    expect(fits).toBe(true)
    await page.getByRole('button', {name:'Transfert', exact:true}).click()
    await expect(page.getByText(/112\s500/)).toBeVisible()
  }
  await signup(page)
  for (const width of [360, 768, 1280, 1440]) {
    await page.setViewportSize({width, height:900})
    await expect(page.getByRole('heading', {name:'Tableau de bord'})).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
  }
  await page.setViewportSize({width:360, height:900})
  await page.getByRole('button', {name:'Ouvrir le menu'}).press('Enter')
  await expect(page.getByRole('navigation', {name:'Mon portefeuille'})).toBeVisible()
})
