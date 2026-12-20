import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import toast from 'react-hot-toast'
import CoordinatorDashboard from './CoordinatorDashboard'
import DeliveryScene, { TruckIcon } from './DeliveryScene'
import Snow from './Snow'
import RouteDemo from './RouteDemo'
import CollectionDashboard from './CollectionDashboard'
import { ProfileForm } from './ProfileForm'
import { accountSession, cacheVerifiedProfile, cacheVerifiedSession, clearAccountCache, requestAccountProfile, type AccountProfile } from './profileCache'
import { api, ApiError, backendEnabled, profileTypes, sessionExpiredEvent, type ProfileType, type Session } from './api'
import VolunteerDashboard from './VolunteerDashboard'
import DeliveryRequestPage from './DeliveryRequestPage'
import { requestPathPrefix } from './route_planner/deliveryPath'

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
    <>
    <section className="hero">
      <div className="hero-copy">
        <span className="kicker">Winter relief in Kolkata</span>
        <h1>Bring <em>warmth</em><br />to every shelter.</h1>
        <p>{role ? descriptions[role] : 'Shelters request supplies, collection centres match them with available stock, and volunteers deliver what’s needed.'}</p>
        <div className="actions">
          {role ? (
            <a className="button primary" href="/dashboard">Open dashboard</a>
          ) : (
            <>
              <a className="button primary" href="/signup">Get started</a>
              <a className="button secondary" href="#route-demo">Explore a route <span aria-hidden="true">↓</span></a>
            </>
          )}
        </div>
      </div>
      <DeliveryScene />
    </section>
    <RouteDemo />
    </>
  )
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
    try {
      const session = accountSession(await api<unknown>(signup ? '/signup' : '/signin', {
        method: 'POST',
        body: JSON.stringify(payload),
      }))
      form.reset()
      toast.dismiss('account-error')
      toast.success(signup ? 'Account created.' : 'Signed in successfully.')
      onSignIn(session)
    } catch (error) {
      toast.error(error instanceof Error ? error.message : 'Could not open the account.', { id: 'account-error' })
    } finally {
      setBusy(false)
    }
  }

  return (
    <PageCard
      title={signup ? 'Create an account' : 'Sign in to HelpingWheel'}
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
                  <label>Store address<input name="location" autoComplete="street-address" required maxLength={250} disabled={busy} /></label>
                </>
              )}
            </>
          )}
          <button className="button primary" type="submit" disabled={busy}>
            {busy ? 'Opening account…' : signup ? 'Sign up' : 'Sign in'}
          </button>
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
  const team = [
    { name: 'Anay Saha', email: 'anaysaha2005@gmail.com' },
    { name: 'Sushar Hembram', email: 'hembramsushar@gmail.com' },
  ]
  return (
    <section className="team">
      <span className="kicker">HelpingWheel</span>
      <h1>Contact the <em>team</em></h1>
      <p>Have a question about a delivery or spotted a problem with a route? Email either of us.</p>
      <div className="people">
        {team.map(({ name, email }) => (
          <article key={email}>
            <span className="initials winter-avatar" aria-hidden="true">{name.split(' ').map(part => part[0]).join('')}</span>
            <h2>{name}</h2>
            <a className="address" href={'mailto:' + email}>{email}</a>
            <a className="button primary" href={`mailto:${email}?subject=HelpingWheel%20inquiry`}>Email {name.split(' ')[0]}</a>
          </article>
        ))}
      </div>
    </section>
  )
}

const pages: Record<string, { title: string; content: ReactNode }> = {
  '/contact': { title: 'Contact | HelpingWheel', content: <ContactPage /> },
  '/about': {
    title: 'About | HelpingWheel',
    content: (
      <PageCard title="About HelpingWheel" description="A shelter may need blankets tonight while a collection centre across Kolkata already has them. HelpingWheel brings the request, available stock and volunteer delivery together in one place.">
        <h2>How a delivery works</h2>
        <ol className="process">
          <li>A shelter coordinator lists the supplies and quantities needed.</li>
          <li>HelpingWheel checks which collection centres can fill the request and compares routes.</li>
          <li>A volunteer picks up the supplies, follows the saved route and confirms delivery.</li>
        </ol>
        <h2>Why the route matters</h2>
        <p>Two roads to the same shelter can have very different air quality. Our Kolkata demo compares the shortest drive with a route that avoids the highest estimated pollution levels. Explore the checkpoints to see where conditions change along the way.</p>
        <a className="button primary" href="/#route-demo">Explore a sample route</a>
      </PageCard>
    ),
  },
}

const missingPage = {
  title: 'Page not found | HelpingWheel',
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
  const [menuOpen, setMenuOpen] = useState(false)
  const menuButton = useRef<HTMLButtonElement>(null)
  const role = session?.role ?? null
  const signedIn = role !== null
  const [path, setPath] = useState(() => window.location.pathname.replace(/\/+$/, '') || '/')

  function replacePath(nextPath: string) {
    window.history.replaceState(null, '', nextPath)
    setPath(nextPath)
  }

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
      toast.error('Your session expired. Sign in again to continue.', { id: 'session-expired' })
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
      else toast.error('Could not check your sign-in status. Check that the server is running.', { id: 'session-check' })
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
        toast.error('Your session expired. Sign in again to continue.', { id: 'session-expired' })
      } else {
        setProfileError(error instanceof Error ? error.message : 'Could not load the profile.')
      }
    }).finally(() => {
      if (!controller.signal.aborted) setLoadingProfile(false)
    })
    return () => controller.abort()
  }, [session])

  function signedInSuccessfully(currentSession: Session) {
    replacePath('/dashboard')
    setMenuOpen(false)
    toast.dismiss('session-expired')
    toast.dismiss('session-check')
    acceptVerifiedSession(currentSession)
  }

  async function signOut() {
    setSigningOut(true)
    try {
      await api('/logout', { method: 'POST' })
      replacePath('/')
      toast.success('Signed out.')
      setMenuOpen(false)
      clearAccountCache()
      setAccount(null)
    } catch {
      toast.error('Could not log out. Please try again.', { id: 'sign-out-error' })
    } finally {
      setSigningOut(false)
    }
  }
  useEffect(() => {
    if (!checkingSession && path === '/' && window.location.hash === '#route-demo') {
      document.getElementById('route-demo')?.scrollIntoView()
    }
  }, [checkingSession, path])

  const requestId = /^\/dashboard\/requests\/([\w-]+)$/.exec(path)?.[1]
  const accountPages = {
    '/': { title: 'HelpingWheel', content: <Home role={role} /> },
    '/dashboard': {
      title: 'Dashboard | HelpingWheel',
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
      title: 'Profile | HelpingWheel',
      content: role ? (
        <PageCard title={role === 'shelter-coordinator' ? 'Shelter profile' : role === 'collection-coordinator' ? 'Collection store profile' : 'Your profile'} description={'Role: ' + profileTypes[role]}>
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
      title: 'Sign up | HelpingWheel',
      content: <AccountPage signup onSignIn={signedIn ? undefined : signedInSuccessfully} />,
    },
    '/signin': {
      title: 'Sign in | HelpingWheel',
      content: <AccountPage signup={false} onSignIn={signedIn ? undefined : signedInSuccessfully} />,
    },
  }
  const routes: typeof pages = { ...pages, ...accountPages }
  const page = requestId ? {
    title: 'Delivery request | HelpingWheel',
    content: role ? <DeliveryRequestPage key={requestId} requestId={requestId} role={role} onCompleted={() => replacePath('/dashboard')} /> : (
      <PageCard title="Delivery request" description="Sign in to open this delivery.">
        <a className="button primary" href={signedIn ? '/dashboard' : '/signin'}>{signedIn ? 'Back to dashboard' : 'Sign in'}</a>
      </PageCard>
    ),
  } : Object.hasOwn(routes, path) ? routes[path] : missingPage
  document.title = page.title

  const linkClass = (primary?: boolean) => primary ? 'button primary account-button' : 'nav-link'

  return (
    <>
      <header className="site-header" onKeyDown={(event) => {
        if (event.key === 'Escape' && menuOpen) {
          setMenuOpen(false)
          menuButton.current?.focus()
        }
      }}>
        <div className="nav-shell">
          <a className="brand" href="/" aria-label="HelpingWheel home"><TruckIcon />HelpingWheel</a>
          <button className="nav-toggle button secondary" ref={menuButton} type="button"
            aria-expanded={menuOpen} aria-controls="main-navigation" onClick={() => setMenuOpen(!menuOpen)}>
            <span className="nav-toggle-mark" aria-hidden="true" />
            Menu
          </button>
          <nav id="main-navigation" className="main-navigation" aria-label="Main navigation" data-open={menuOpen}>
            <div className="site-links">
              {navigation.filter(({ primary, signedInOnly }) => signedIn ? !primary : !signedInOnly).map(({ href, label, primary }) => (
                <a key={href} href={href} className={href === '/signin' ? 'nav-link' : linkClass(primary)} aria-current={path === href ? 'page' : href === '/dashboard' && path.startsWith(requestPathPrefix) && role ? 'location' : undefined}>
                  {label}
                </a>
              ))}
            </div>
            {signedIn && (
              <div className="account-actions">
                <a className="profile-icon" href="/profile" aria-label="Edit profile" aria-current={path === '/profile' ? 'page' : undefined}>
                  <span aria-hidden="true" />
                  <span className="profile-link-text">Profile</span>
                </a>
                <button className="button primary account-button" type="button" onClick={signOut} disabled={signingOut}>Logout</button>
              </div>
            )}
          </nav>
        </div>
      </header>
      <main className={path === '/' ? 'site-main home-main' : 'site-main'}>
        <Snow />
        {checkingSession ? <PageCard title="HelpingWheel" description="Checking your session…" /> : page.content}
      </main>
      <footer className="site-footer"><p>HelpingWheel &nbsp; · &nbsp; <a href="/contact">Contact the team</a></p></footer>
    </>
  )
}
