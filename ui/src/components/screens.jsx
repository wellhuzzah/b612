import { useEffect, useMemo, useState } from 'react'
import Planet from './Planet'
import { Art, EventRow, KindMark, Choice } from './ui'
import { describe, latest, running, totals } from '../lib/derive'
import { ago, amount, clock, DAY, dayKey, dayLabel, HOUR, iso, span, startOfDay, stopwatch, t, useNow } from '../lib/time'
import {
	cancelPasskey,
	isRunning,
	loadWindow,
	login,
	passkeyAutofillSupported,
	passkeyCancelled,
	passkeyLogin,
	passkeysSupported,
	save,
	useStore,
} from '../lib/store'

// After this long without a feed, the clock turns rose: newborns usually eat every 2-3 hours
const FEED_NUDGE = 3 * HOUR

function Running({ event, now, onOpen }) {
	const word = event.kind === 'sleep' ? 'Sleeping' : `Nursing, ${event.details.side === 'both' ? 'both sides' : event.details.side}`
	function stop() {
		const end = Date.now()
		if (end - t(event.start_at) > 2 * DAY) return onOpen(event) // a forgotten timer: set the real end
		const length = span(end - t(event.start_at))
		save({ ...event, end_at: iso(end) }, event.kind === 'sleep' ? `Logged ${length} of sleep` : `Logged ${length} of nursing`)
	}
	return (
		<div className={`running kind-${event.kind}`}>
			<button type="button" className="running-what" onClick={() => onOpen(event)}>
				<KindMark kind={event.kind} />
				<span>
					<span className="running-word">{word}</span>
					<span className="running-since">since {clock(t(event.start_at))}</span>
				</span>
			</button>
			<span className="running-clock" aria-label={`for ${span(now - t(event.start_at))}`}>
				{stopwatch(now - t(event.start_at))}
			</span>
			<button type="button" className="primary small" onClick={stop}>
				{event.kind === 'sleep' ? 'Woke up' : 'Done'}
			</button>
		</div>
	)
}

export function Home({ list, onOpen }) {
	const { prefs } = useStore()
	const timers = running(list)
	const now = useNow(timers.length ? 1000 : 20_000)
	const feed = latest(list, 'feed')
	const diaper = latest(list, 'diaper')
	const sleep = latest(list, 'sleep')
	const day = totals(list, now - DAY, now)
	const recent = list.filter((e) => t(e.start_at) >= now - DAY && !isRunning(e))
	const sinceFeed = feed ? now - t(feed.start_at) : null
	const feedRunning = feed && feed.end_at === null

	return (
		<main className="home">
			<section className="hero" aria-labelledby="hero-label">
				<Art slot="hero" className="hero-art" fallback={<Planet />} />
				<p id="hero-label" className="hero-label">
					{feedRunning ? 'Feeding now' : 'Last fed'}
				</p>
				{feed ? (
					<>
						<p className={`hero-clock ${sinceFeed > FEED_NUDGE && !feedRunning ? 'late' : ''}`}>
							{feedRunning ? stopwatch(sinceFeed) : sinceFeed < 60_000 ? 'Just now' : span(sinceFeed)}
						</p>
						<button type="button" className="hero-detail" onClick={() => onOpen(feed)}>
							{feedRunning ? describe(feed, prefs.unit, now).detail : `${describe(feed, prefs.unit, now).detail}, at ${clock(t(feed.start_at))}`}
							{feed.created_by ? `. ${feed.created_by} logged it.` : ''}
						</button>
					</>
				) : (
					<p className="hero-empty">Nothing logged yet. Tap Feed below after the first one.</p>
				)}
			</section>

			{timers.length > 0 && (
				<section className="timers" aria-label="Running now">
					{timers.map((e) => (
						<Running key={e.id} event={e} now={now} onOpen={onOpen} />
					))}
				</section>
			)}

			<section className="glance" aria-label="At a glance">
				<div className="glance-item kind-diaper">
					<span className="glance-label">Last diaper</span>
					<span className="glance-value">{diaper ? ago(now - t(diaper.start_at)) : 'None yet'}</span>
					{diaper && <span className="glance-detail">{describe(diaper, prefs.unit).detail}</span>}
				</div>
				<div className="glance-item kind-sleep">
					<span className="glance-label">{sleep && sleep.end_at === null ? 'Asleep for' : 'Awake for'}</span>
					<span className="glance-value">
						{!sleep ? 'Not logged' : now - t(sleep.end_at ?? sleep.start_at) < 60_000 ? 'Just now' : span(now - t(sleep.end_at ?? sleep.start_at))}
					</span>
					{sleep && sleep.end_at && <span className="glance-detail">Woke at {clock(t(sleep.end_at))}</span>}
				</div>
			</section>

			<section className="day" aria-labelledby="day-label">
				<h2 id="day-label">Last 24 hours</h2>
				<dl className="totals">
					<div className="kind-feed">
						<dt>Feeds</dt>
						<dd>{day.feeds}</dd>
						<dd className="sub">
							{[day.bottleMl ? amount(day.bottleMl, prefs.unit) : null, day.nursingMs ? `${span(day.nursingMs)} nursing` : null].filter(Boolean).join(', ') || 'none'}
						</dd>
					</div>
					<div className="kind-diaper">
						<dt>Diapers</dt>
						<dd>{day.diapers}</dd>
						<dd className="sub">{day.wet} wet, {day.dirty} dirty</dd>
					</div>
					<div className="kind-sleep">
						<dt>Sleep</dt>
						<dd>{span(day.sleepMs)}</dd>
						<dd className="sub">logged</dd>
					</div>
				</dl>
			</section>

			{recent.length > 0 && (
				<section className="recent" aria-labelledby="recent-label">
					<h2 id="recent-label">Today and overnight</h2>
					<ul className="rows">
						{recent.map((e) => (
							<EventRow key={e.id} event={e} unit={prefs.unit} now={now} onOpen={onOpen} />
						))}
					</ul>
				</section>
			)}
		</main>
	)
}

const FILTERS = [
	['all', 'All'],
	['feed', 'Feeds'],
	['sleep', 'Sleep'],
	['diaper', 'Diapers'],
]

export function History({ list, onOpen }) {
	const { prefs } = useStore()
	const now = useNow(60_000)
	const [filter, setFilter] = useState('all')
	const [from, setFrom] = useState(() => +startOfDay(Date.now() - 6 * DAY))
	const [status, setStatus] = useState('loading')

	useEffect(() => {
		let live = true
		loadWindow(new Date(from), new Date(from + 7 * DAY))
			.then(() => live && setStatus('ok'))
			.catch(() => live && setStatus('offline'))
		return () => {
			live = false
		}
	}, [from])

	const shown = useMemo(() => list.filter((e) => t(e.start_at) >= from && (filter === 'all' || e.kind === filter)), [list, from, filter])

	// For feeds: how long after the feed before it each one came
	const gaps = useMemo(() => {
		const feeds = list.filter((e) => e.kind === 'feed')
		const out = {}
		feeds.forEach((e, i) => {
			if (feeds[i + 1]) out[e.id] = t(e.start_at) - t(feeds[i + 1].start_at)
		})
		return out
	}, [list])

	const days = useMemo(() => {
		const groups = new Map()
		for (const e of shown) {
			const k = dayKey(t(e.start_at))
			if (!groups.has(k)) groups.set(k, [])
			groups.get(k).push(e)
		}
		return [...groups.entries()]
	}, [shown])

	return (
		<main className="history">
			<Choice label="Show" options={FILTERS} value={filter} onChange={setFilter} />
			{days.length === 0 && status !== 'loading' && (
				<div className="empty">
					<Art slot="empty" className="empty-art" />
					<p className="hero-empty">Nothing logged in these days{filter === 'all' ? '' : ' of this kind'}.</p>
				</div>
			)}
			{days.map(([key, items]) => {
				const [y, m, d] = key.split('-').map(Number)
				const start = +new Date(y, m - 1, d)
				const sum = totals(list, start, start + DAY)
				return (
					<section key={key} className="history-day">
						<header>
							<h2>{dayLabel(key, new Date(now))}</h2>
							<p className="day-sum">
								{sum.feeds} feeds{sum.bottleMl ? ` (${amount(sum.bottleMl, prefs.unit)})` : ''}, {sum.wet} wet, {sum.dirty} dirty, {span(sum.sleepMs)} sleep
							</p>
						</header>
						<ul className="rows">
							{items.map((e) => (
								<EventRow
									key={e.id}
									event={e}
									unit={prefs.unit}
									now={now}
									onOpen={onOpen}
									aside={filter === 'feed' && gaps[e.id] ? `${span(gaps[e.id])} after the one before` : null}
								/>
							))}
						</ul>
					</section>
				)
			})}
			<div className="history-more">
				{status === 'loading' && <p className="hint">Loading…</p>}
				{status === 'offline' && <p className="hint">No connection. Showing what this phone has.</p>}
				<button type="button" className="secondary" onClick={() => {
						setStatus('loading')
						setFrom(from - 7 * DAY)
					}} disabled={status === 'loading'}>
					Show the week before
				</button>
			</div>
		</main>
	)
}

export function Login() {
	const [username, setUsername] = useState('')
	const [password, setPassword] = useState('')
	const [code, setCode] = useState('')
	const [error, setError] = useState(null)
	const [busy, setBusy] = useState(false)
	const canPasskey = passkeysSupported()

	// Offer saved passkeys in the username field's suggestions (iPhone: above the keyboard)
	useEffect(() => {
		let live = true
		passkeyAutofillSupported().then((ok) => {
			if (!ok || !live) return
			passkeyLogin({ autofill: true }).catch((err) => {
				if (live && !passkeyCancelled(err)) setError(err.message)
			})
		})
		return () => {
			live = false
			cancelPasskey()
		}
	}, [])

	async function withPasskey() {
		setBusy(true)
		setError(null)
		try {
			await passkeyLogin()
		} catch (err) {
			if (!passkeyCancelled(err)) setError(err.status === 0 ? 'No connection. Try again when you have signal.' : err.message)
		} finally {
			setBusy(false)
		}
	}

	async function submit(e) {
		e.preventDefault()
		setBusy(true)
		setError(null)
		try {
			await login(username, password, code)
		} catch (err) {
			setError(err.status === 0 ? 'No connection. Try again when you have signal.' : err.message)
			setCode('')
		} finally {
			setBusy(false)
		}
	}

	return (
		<main className="login">
			<Planet className="big" />
			<h1>B-612</h1>
			<p className="login-sub">Sign in to continue.</p>
			{canPasskey && (
				<>
					<button type="button" className="primary passkey-button" onClick={withPasskey} disabled={busy}>
						Sign in with a passkey
					</button>
					<p className="login-or">or with your password and code</p>
				</>
			)}
			<form onSubmit={submit}>
				<label className="field">
					<span>Username</span>
					<input
						name="username"
						autoComplete="username webauthn"
						autoCapitalize="none"
						autoCorrect="off"
						spellCheck={false}
						required
						value={username}
						onChange={(e) => setUsername(e.target.value)}
					/>
				</label>
				<label className="field">
					<span>Password</span>
					<input
						name="password"
						type="password"
						autoComplete="current-password"
						required
						value={password}
						onChange={(e) => setPassword(e.target.value)}
					/>
				</label>
				<label className="field">
					<span>Code from your authenticator app</span>
					<input
						name="code"
						inputMode="numeric"
						autoComplete="one-time-code"
						pattern="[0-9 ]*"
						maxLength={7}
						required
						value={code}
						onChange={(e) => setCode(e.target.value)}
					/>
				</label>
				{error && <p className="hint warn" role="alert">{error}</p>}
				<button type="submit" className={canPasskey ? 'secondary' : 'primary'} disabled={busy}>
					{busy ? 'Signing in…' : 'Sign in'}
				</button>
			</form>
		</main>
	)
}
