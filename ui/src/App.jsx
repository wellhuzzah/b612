import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { History, Home, Login } from './components/screens'
import { Summary } from './components/summary'
import { DiaperSheet, EditSheet, FeedSheet, SettingsSheet, SleepSheet } from './components/sheets'
import { Toast } from './components/ui'
import { sorted } from './lib/derive'
import { iso, span, t } from './lib/time'
import { isRunning, save, useStore } from './lib/store'

export default function App() {
	const store = useStore()
	const [view, setView] = useState('home')
	const [sheet, setSheet] = useState(null) // { kind: 'feed' | 'sleep' | 'diaper' | 'edit' | 'settings', event? }
	const list = useMemo(() => sorted(store.events), [store.events])
	const close = useCallback(() => setSheet(null), [])
	const open = useCallback((event) => setSheet({ kind: 'edit', event }), [])

	// Android's back gesture closes an open sheet instead of leaving the app: opening a sheet adds
	// a history entry and Back pops it. Closing with a button pops that entry ourselves; the
	// popstate this causes is skipped (skipPops). One listener for the app's lifetime, so a skip is
	// always consumed, even when it arrives after the sheet is gone or another has opened.
	const sheetOpen = sheet !== null
	const openNow = useRef(false)
	const skipPops = useRef(0)
	const closedByBack = useRef(false)
	useEffect(() => {
		const onPop = () => {
			if (skipPops.current > 0) {
				skipPops.current -= 1
				return
			}
			if (openNow.current) {
				closedByBack.current = true
				setSheet(null)
			}
		}
		window.addEventListener('popstate', onPop)
		return () => window.removeEventListener('popstate', onPop)
	}, [])
	useEffect(() => {
		openNow.current = sheetOpen
		if (!sheetOpen) return
		history.pushState({ sheet: true }, '')
		return () => {
			if (closedByBack.current) {
				closedByBack.current = false
				return
			}
			skipPops.current += 1
			history.back()
		}
	}, [sheetOpen])

	if (store.phase === 'loading') return <div className="splash" aria-busy="true" />
	if (store.phase === 'signed-out') return <Login />

	const sleeping = list.find((e) => e.kind === 'sleep' && isRunning(e))

	function sleepButton() {
		if (!sleeping) return setSheet({ kind: 'sleep' })
		const end = Date.now()
		if (end - t(sleeping.start_at) > 2 * 24 * 3600 * 1000) return open(sleeping)
		save({ ...sleeping, end_at: iso(end) }, `Logged ${span(end - t(sleeping.start_at))} of sleep`)
	}

	return (
		<div className="app">
			<header className="top">
				<div className="who">
					<h1>B-612</h1>
				</div>
				<button type="button" className="ghost" onClick={() => setSheet({ kind: 'settings' })}>
					Settings
				</button>
			</header>

			<nav className="tabs" aria-label="Views">
				<button type="button" aria-pressed={view === 'home'} onClick={() => setView('home')}>
					Now
				</button>
				<button type="button" aria-pressed={view === 'history'} onClick={() => setView('history')}>
					History
				</button>
				<button type="button" aria-pressed={view === 'summary'} onClick={() => setView('summary')}>
					Summary
				</button>
			</nav>

			{(store.offline || store.pending.length > 0) && (
				<p className="sync" role="status">
					{store.offline ? 'No connection. ' : ''}
					{store.pending.length
						? `${store.pending.length} ${store.pending.length === 1 ? 'entry is' : 'entries are'} waiting to send.`
						: 'Showing what this phone has.'}
				</p>
			)}

			{view === 'home' && <Home list={list} onOpen={open} />}
			{view === 'history' && <History list={list} onOpen={open} />}
			{view === 'summary' && <Summary list={list} />}

			<Toast toast={store.toast} />

			<footer className="actions">
				<button type="button" className="act kind-feed" onClick={() => setSheet({ kind: 'feed' })}>
					Feed
				</button>
				<button type="button" className="act kind-sleep" onClick={sleepButton}>
					{sleeping ? 'Woke up' : 'Sleep'}
				</button>
				<button type="button" className="act kind-diaper" onClick={() => setSheet({ kind: 'diaper' })}>
					Diaper
				</button>
			</footer>

			{sheet?.kind === 'feed' && <FeedSheet onClose={close} list={list} />}
			{sheet?.kind === 'sleep' && <SleepSheet onClose={close} />}
			{sheet?.kind === 'diaper' && <DiaperSheet onClose={close} />}
			{sheet?.kind === 'edit' && <EditSheet key={sheet.event.id} event={sheet.event} onClose={close} />}
			{sheet?.kind === 'settings' && <SettingsSheet onClose={close} />}
		</div>
	)
}
