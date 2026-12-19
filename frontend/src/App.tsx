import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import CoordinatorDashboard from './CoordinatorDashboard'
import CollectionDashboard from './CollectionDashboard'
import { ProfileForm } from './ProfileForm'
import { accountSession, cacheVerifiedProfile, cacheVerifiedSession, clearAccountCache, requestAccountProfile, type AccountProfile } from './profileCache'
import { api, ApiError, backendEnabled, profileTypes, sessionExpiredEvent, type ProfileType, type Session } from './api'
import VolunteerDashboard, { requestPathPrefix, VolunteerRequestPage } from './VolunteerDashboard'

const navigation = [
  { href: '/dashboard', label: 'Dashboard', signedInOnly: true },
  { href: '/about', label: 'About' },
  { href: '/contact', label: 'Contact' },
  { href: '/signin', label: 'Sign in', primary: true },
  { href: '/signup', label: 'Sign up', primary: true },
]

function Home({ role }: { role: ProfileType | null }) {
  const descriptions = {
    volunteer: 'View pending deliveries and open your current route.',
    'shelter-coordinator': 'Manage shelter supply requests and update your contact details.',
    'collection-coordinator': 'Manage your collection store and keep inventory up to date.',
  }

  return (
    <section className="hero">
      <div className="hero-copy">
        <h1>Welcome to <span>myapp.</span></h1>
        <p>{role ? descriptions[role] : backendEnabled ? 'Create an account to get started, or sign in if you already have one.' : 'Explore how volunteers and shelter coordinators manage winter supply deliveries.'}</p>
        <div className="actions">
          {role ? (
            <a className="button primary" href="/dashboard">Open dashboard</a>
          ) : (
            <>
              <a className="button primary account-button" href="/signup">Sign up</a>
              <a className="button primary account-button" href="/signin">Sign in</a>
            </>
          )}
        </div>
      </div>
      <div className="hero-art" aria-hidden="true">
        <div className="orbit orbit-outer" />
        <div className="orbit orbit-inner" />
        <div className="art-mark"><BrandMark /></div>
      </div>
    </section>
  )
}

function BrandMark() {
  return <span className="brand-mark" aria-hidden="true">m</span>
}

function PageCard({ title, description, children }: {
  title: string
  description: string
  children?: ReactNode
}) {
  return (
    <section className="page-card">
      <h1>{title}</h1>
      <p>{description}</p>
      {children}
    </section>
  )
}

function AccountPage({ signup, onSignIn }: { signup: boolean; onSignIn?: (session: Session) => void }) {
  const [signupRole, setSignupRole] = useState('')
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!onSignIn || busy) return
    const form = event.currentTarget
    const fields = new FormData(form)
    const credentials = { email: fields.get('email'), password: fields.get('password') }
    const collectionStore = signupRole === 'collection-coordinator' ? {
      storeName: fields.get('storeName'),
      coordinatorName: fields.get('coordinatorName'),
      location: fields.get('location'),
    } : undefined
    const payload = signup ? { ...credentials, role: signupRole, phone: fields.get('phone'), collectionStore } : credentials
    setBusy(true)
    setStatus('')
    try {
      const session = accountSession(await api<unknown>(signup ? '/signup' : '/signin', {
        method: 'POST',
        body: JSON.stringify(payload),
      }))
      form.reset()
      onSignIn(session)
    } catch (error) {
      setStatus(error instanceof Error ? error.message : 'Could not open the account.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <PageCard
      title={signup ? 'Create an account' : 'Sign in to myapp'}
      description={!backendEnabled ? 'The backend is not connected.'
        : !onSignIn ? 'You are already signed in.'
        : signup ? 'Choose a role and create an account with your email and password.'
        : 'Sign in with your email and password.'}
    >
      {!backendEnabled ? (
        <p>{signup ? 'Account creation' : 'Email and password sign-in'} will be available when a backend is connected.</p>
      ) : onSignIn ? (
        <form onSubmit={handleSubmit} key={String(signup)}>
          <label>Email<input name="email" type="email" autoComplete="username" required maxLength={254} disabled={busy} /></label>
          <label>
            Password
            <input name="password" type="password" autoComplete={signup ? 'new-password' : 'current-password'}
              required disabled={busy} />
          </label>
          {signup && (
            <>
              <label>Phone number<input name="phone" type="tel" autoComplete="tel" required maxLength={40} disabled={busy} /></label>
              <label>Role
                <select name="role" required disabled={busy} value={signupRole} onChange={(event) => setSignupRole(event.target.value)}>
                  <option value="" disabled>Select your role</option>
                  <option value="volunteer">Volunteer</option>
                  <option value="shelter-coordinator">Shelter Coordinator</option>
                  <option value="collection-coordinator">Collection Coordinator</option>
                </select>
              </label>
              {signupRole === 'collection-coordinator' && (
                <>
                  <label>Collection store name<input name="storeName" autoComplete="organization" required maxLength={100} disabled={busy} /></label>
                  <label>Coordinator name<input name="coordinatorName" autoComplete="name" required maxLength={100} disabled={busy} /></label>
                  <label>Store location<input name="location" autoComplete="street-address" required maxLength={250} disabled={busy} /></label>
                </>
              )}
            </>
          )}
          <button className="button primary" type="submit" disabled={busy}>
            {busy ? 'Opening account…' : signup ? 'Sign up' : 'Sign in'}
          </button>
          <div className="form-status" role="status">{status}</div>
        </form>
      ) : (
        <a className="button primary" href="/dashboard">Open dashboard</a>
      )}
      <p className="account-link">
        {signup ? 'Already have an account?' : 'Need an account?'}{' '}
        <a href={signup ? '/signin' : '/signup'}>{signup ? 'Sign in' : 'Sign up'}</a>
      </p>
    </PageCard>
  )
}

function ContactPage() {
  const [status, setStatus] = useState('')

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setStatus('Your message could not be sent. Contact delivery is unavailable.')
  }

  return (
    <PageCard title="Contact" description="Have a question or feedback about myapp?">
      <form onSubmit={handleSubmit}>
        <label>Name<input name="name" autoComplete="name" required /></label>
        <label>Email<input name="email" type="email" autoComplete="email" required /></label>
        <label>Message<textarea name="message" rows={5} required /></label>
        <button className="button primary" type="submit">Send message</button>
        <div className="form-status" role="status">{status}</div>
      </form>
    </PageCard>
  )
}

const pages: Record<string, { title: string; content: ReactNode }> = {
  '/about': {
    title: 'About | myapp',
    content: (
      <PageCard title="About myapp" description="myapp is a new project. This site is where you can find account access and get in touch with feedback or questions.">
        <a className="button primary" href="/contact">Contact</a>
      </PageCard>
    ),
  },
}

const missingPage = {
  title: 'Page not found | myapp',
  content: (
    <PageCard title="Page not found" description="This page may have moved or the address may be incorrect.">
      <a className="button primary" href="/">Back to home</a>
    </PageCard>
  ),
}

export default function App() {
  const [account, setAccount] = useState<{ session: Session; profile: AccountProfile | null } | null>(null)
  const [loadingProfile, setLoadingProfile] = useState(false)
  const [profileError, setProfileError] = useState('')
  const session = account?.session ?? null
  const [checkingSession, setCheckingSession] = useState(backendEnabled)
  const [signingOut, setSigningOut] = useState(false)
  const [notice, setNotice] = useState('')
  const role = session?.role ?? null
  const signedIn = role !== null
  const path = window.location.pathname.replace(/\/+$/, '') || '/'

  function acceptVerifiedSession(currentSession: Session) {
    const profile = cacheVerifiedSession(currentSession)
    setLoadingProfile(true)
    setProfileError('')
    setAccount({ session: currentSession, profile })
  }

  useEffect(() => {
    if (!backendEnabled) return

    function expireSession() {
      clearAccountCache()
      setAccount(null)
      setNotice('Your session expired. Sign in again to continue.')
    }

    window.addEventListener(sessionExpiredEvent, expireSession)
    return () => window.removeEventListener(sessionExpiredEvent, expireSession)
  }, [])

  useEffect(() => {
    if (!backendEnabled) {
      clearAccountCache()
      return
    }
    const controller = new AbortController()
    api<unknown>('/session', { signal: controller.signal }).then((result) => {
      if (!controller.signal.aborted) acceptVerifiedSession(accountSession(result))
    }).catch((error: unknown) => {
      if (controller.signal.aborted) return
      if (error instanceof ApiError && error.status === 401) clearAccountCache()
      else setNotice('Could not check your sign-in status. Check that the server is running.')
    }).finally(() => {
      if (!controller.signal.aborted) setCheckingSession(false)
    })
    return () => controller.abort()
  }, [])

  useEffect(() => {
    if (!session) return
    const controller = new AbortController()
    requestAccountProfile(session, { signal: controller.signal }).then((profile) => {
      if (controller.signal.aborted) return
      cacheVerifiedProfile(session, profile)
      setAccount((current) => current?.session === session ? { session, profile } : current)
    }).catch((error: unknown) => {
      if (controller.signal.aborted) return
      if (error instanceof ApiError && error.status === 401) {
        clearAccountCache()
        setAccount((current) => current?.session === session ? null : current)
        setNotice('Your session expired. Sign in again to continue.')
      } else {
        setProfileError(error instanceof Error ? error.message : 'Could not load the profile.')
      }
    }).finally(() => {
      if (!controller.signal.aborted) setLoadingProfile(false)
    })
    return () => controller.abort()
  }, [session])

  function signedInSuccessfully(currentSession: Session) {
    window.history.replaceState(null, '', '/dashboard')
    setNotice('')
    acceptVerifiedSession(currentSession)
  }

  async function signOut() {
    setSigningOut(true)
    setNotice('')
    try {
      await api('/logout', { method: 'POST' })
      window.history.replaceState(null, '', '/')
      clearAccountCache()
      setAccount(null)
    } catch {
      setNotice('Could not log out. Please try again.')
    } finally {
      setSigningOut(false)
    }
  }
  const requestId = /^\/dashboard\/requests\/([\w-]+)$/.exec(path)?.[1]
  const accountPages = {
    '/': { title: 'myapp', content: <Home role={role} /> },
    '/dashboard': {
      title: 'Dashboard | myapp',
      content: role === 'volunteer' ? <VolunteerDashboard />
        : role === 'shelter-coordinator' ? <CoordinatorDashboard />
        : role === 'collection-coordinator' ? <CollectionDashboard collection={account?.profile && 'collectionId' in account.profile ? account.profile : null} />
        : (
        <PageCard title="Dashboard" description={backendEnabled ? 'Sign in to open your dashboard.' : 'Dashboards will be available when a backend is connected.'}>
          <a className="button primary" href="/signin">Sign in</a>
        </PageCard>
      ),
    },
    '/profile': {
      title: 'Profile | myapp',
      content: role ? (
        <PageCard title={role === 'shelter-coordinator' ? 'Shelter profile' : role === 'collection-coordinator' ? 'Collection store profile' : 'Your profile'} description={profileTypes[role]}>
          {session && (
            <ProfileForm
              session={session}
              details={account?.profile ?? null}
              loading={loadingProfile}
              error={profileError}
              onSaved={(profile) => {
                cacheVerifiedProfile(session, profile)
                setProfileError('')
                setAccount((current) => current?.session === session ? { session, profile } : current)
              }}
            />
          )}
        </PageCard>
      ) : (
        <PageCard title="Your profile" description="Sign in to edit your profile.">
          <a className="button primary" href="/signin">Sign in</a>
        </PageCard>
      ),
    },
    '/signup': {
      title: 'Sign up | myapp',
      content: <AccountPage signup onSignIn={signedIn ? undefined : signedInSuccessfully} />,
    },
    '/signin': {
      title: 'Sign in | myapp',
      content: <AccountPage signup={false} onSignIn={signedIn ? undefined : signedInSuccessfully} />,
    },
  }
  const routes: typeof pages = { ...pages, ...accountPages }
  const page = requestId ? {
    title: 'Delivery request | myapp',
    content: role === 'volunteer' ? <VolunteerRequestPage key={requestId} requestId={requestId} /> : (
      <PageCard title="Delivery request" description="Open this request from the Volunteer dashboard.">
        <a className="button primary" href={signedIn ? '/dashboard' : '/signin'}>{signedIn ? 'Back to dashboard' : 'Sign in'}</a>
      </PageCard>
    ),
  } : Object.hasOwn(routes, path) ? routes[path] : missingPage
  document.title = page.title

  const linkClass = (primary?: boolean) => primary ? 'button primary account-button' : 'nav-link'

  return (
    <>
      <header className="site-header">
        <div className={signedIn ? 'nav-shell signed-in-nav' : 'nav-shell'}>
          <a className="brand" href="/" aria-label="myapp home"><BrandMark />myapp</a>
          <nav aria-label="Main navigation">
            <div className="site-links">
              {navigation.filter(({ primary, signedInOnly }) => signedIn ? !primary : !signedInOnly).map(({ href, label, primary }) => (
                <a key={href} href={href} className={linkClass(primary)} aria-current={path === href ? 'page' : href === '/dashboard' && path.startsWith(requestPathPrefix) && role === 'volunteer' ? 'location' : undefined}>
                  {label}
                </a>
              ))}
            </div>
            {signedIn && (
              <div className="account-actions">
                <a className="profile-icon" href="/profile" aria-label="Edit profile" aria-current={path === '/profile' ? 'page' : undefined}>
                  <span aria-hidden="true" />
                </a>
                <button className="button primary account-button" type="button" onClick={signOut} disabled={signingOut}>Logout</button>
              </div>
            )}
          </nav>
        </div>
      </header>
      <main className={path === '/' ? 'site-main home-main' : 'site-main'}>
        {notice && <p className="session-notice" role="alert">{notice}</p>}
        {checkingSession ? <PageCard title="myapp" description="Checking your session…" /> : page.content}
      </main>
    </>
  )
}
