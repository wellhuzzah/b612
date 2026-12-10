// App state, and the line to the server.
//
// Saving is optimistic: an entry shows at once and goes into a queue of pending changes, which is
// sent in order. Every change is a PUT or DELETE of one event by its id, so sending one twice is
// harmless: when the connection drops, the queue keeps the change and tries again later. The
// queue and the last two days of entries are kept on the phone, so the app opens with no signal.
import {
	browserSupportsWebAuthn,
	browserSupportsWebAuthnAutofill,
	startAuthentication,
	startRegistration,
	WebAuthnAbortService,
} from '@simplewebauthn/browser'
import { useSyncExternalStore } from 'react'
import { DAY, iso, t } from './time'

const CACHE_KEY = 'b612.cache.v1'
const PREFS_KEY = 'b612.prefs.v1'
const HOME_WINDOW = 2 * DAY
const RETRY_MS = 15_000
const REFRESH_MS = 30_000

const DEFAULT_PREFS = { unit: 'oz', feedMethod: 'bottle', milk: 'formula', bottleOz: 2, bottleMl: 60 }

export class ApiError extends Error {
	constructor(status, message) {
		super(message)
		this.status = status // 0: never reached the server
	}
}

async function api(method, path, body) {
	let res
	try {
		res = await fetch('/api' + path, {
			method,
			headers: body ? { 'Content-Type': 'application/json' } : undefined,
			body: body ? JSON.stringify(body) : undefined,
			credentials: 'same-origin',
		})
	} catch {
		throw new ApiError(0, 'No connection')
	}
	if (res.status === 204) return null
	let data = null
	try {
		data = await res.json()
	} catch {
		// a proxy error page, not JSON
	}
	if (!res.ok) {
		let detail = data?.detail
		if (Array.isArray(detail)) detail = detail.map((d) => String(d.msg).replace(/^Value error, /, '')).join('; ')
		throw new ApiError(res.status, detail || `The server answered ${res.status}`)
	}
	return data
}

const retryable = (e) => e.status === 0 || e.status >= 500

function readJson(key, fallback) {
	try {
		return JSON.parse(localStorage.getItem(key)) ?? fallback
	} catch {
		return fallback
	}
}

const cache = readJson(CACHE_KEY, {})
let state = {
	phase: cache.user ? 'ready' : 'loading', // loading | signed-out | ready
	user: cache.user ?? null,
	events: cache.events ?? {}, // id -> event
	pending: cache.pending ?? [], // [{ type: 'put', event } | { type: 'delete', id }]
	offline: false,
	toast: null,
	art: cache.art ?? {}, // slot -> URL of an illustration (signed-in only)
	prefs: { ...DEFAULT_PREFS, ...readJson(PREFS_KEY, {}) },
}

const listeners = new Set()
function set(patch) {
	state = { ...state, ...patch }
	listeners.forEach((l) => l())
}

export function useStore() {
	return useSyncExternalStore(
		(l) => {
			listeners.add(l)
			return () => listeners.delete(l)
		},
		() => state,
	)
}

export const getState = () => state

function persist() {
	const since = Date.now() - HOME_WINDOW
	const recent = Object.fromEntries(
		Object.entries(state.events).filter(([, e]) => e.end_at === null || t(e.start_at) >= since),
	)
	try {
		localStorage.setItem(
			CACHE_KEY,
			JSON.stringify({ user: state.user, art: state.art, events: recent, pending: state.pending }),
		)
	} catch {
		// storage full or blocked: the app still works, it just can't open offline
	}
}

export function setPrefs(patch) {
	const prefs = { ...state.prefs, ...patch }
	localStorage.setItem(PREFS_KEY, JSON.stringify(prefs))
	set({ prefs })
}

// --- events ------------------------------------------------------------------------------

export const isInstant = (e) => e.kind === 'diaper' || (e.kind === 'feed' && e.details.method === 'bottle')
export const isRunning = (e) => e.end_at === null && !isInstant(e)

function newId() {
	if (crypto.randomUUID) return crypto.randomUUID()
	const b = crypto.getRandomValues(new Uint8Array(16))
	b[6] = (b[6] & 0x0f) | 0x40
	b[8] = (b[8] & 0x3f) | 0x80
	const h = [...b].map((x) => x.toString(16).padStart(2, '0')).join('')
	return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`
}

export function makeEvent(kind, fields) {
	return { id: newId(), kind, end_at: null, details: {}, note: null, ...fields }
}

const body = (e) => ({ kind: e.kind, start_at: e.start_at, end_at: e.end_at, details: e.details, note: e.note || null })

/** Pending changes laid over a set of events from the server. */
function overlay(events) {
	const out = { ...events }
	for (const op of state.pending) {
		if (op.type === 'put') out[op.event.id] = { ...op.event, pending: true }
		else delete out[op.id]
	}
	return out
}

function showToast(message, undo) {
	set({ toast: { id: newId(), message, undo } })
}

export function dismissToast() {
	set({ toast: null })
}

/** Save a new or changed event. `message` shows in a toast with an Undo button. */
export function save(event, message) {
	const prev = state.events[event.id] ?? null
	const local = {
		...event,
		end_at: isInstant(event) ? event.start_at : event.end_at,
		created_by: prev?.created_by ?? state.user?.name,
		updated_by: state.user?.name,
	}
	const pending = [...state.pending, { type: 'put', event: local }]
	set({ pending, events: { ...state.events, [local.id]: { ...local, pending: true } } })
	persist()
	flush()
	if (message) showToast(message, () => (prev ? save(prev) : remove(local)))
}

export function remove(event, message) {
	const events = { ...state.events }
	delete events[event.id]
	set({ events, pending: [...state.pending, { type: 'delete', id: event.id }] })
	persist()
	flush()
	if (message) showToast(message, () => save(event))
}

let flushing = false
let retryTimer = null

export async function flush() {
	if (flushing || state.phase !== 'ready') return
	flushing = true
	try {
		while (state.pending.length) {
			const op = state.pending[0]
			try {
				let saved = null
				if (op.type === 'put') saved = await api('PUT', `/events/${op.event.id}`, body(op.event))
				else await api('DELETE', `/events/${op.id}`)
				const rest = state.pending.slice(1)
				const events = { ...state.events }
				const id = op.type === 'put' ? op.event.id : op.id
				if (saved && !rest.some((o) => (o.event?.id ?? o.id) === id)) events[id] = saved
				set({ pending: rest, events, offline: false })
			} catch (e) {
				if (retryable(e)) {
					set({ offline: true })
					clearTimeout(retryTimer)
					retryTimer = setTimeout(flush, RETRY_MS)
					break
				}
				if (e.status === 401) {
					set({ phase: 'signed-out' })
					break
				}
				// The server refused it (it fails a check): drop it rather than retry forever
				set({ pending: state.pending.slice(1) })
				showToast(`Not saved: ${e.message}`)
				refresh()
			}
		}
	} finally {
		flushing = false
		persist()
	}
}

/** Fetch [start, end) from the server and replace what we hold for that span. */
export async function loadWindow(start, end = null) {
	const q = new URLSearchParams({ start: iso(start) })
	if (end) q.set('end', iso(end))
	const data = await api('GET', `/events?${q}`)
	const lo = +new Date(start)
	const hi = end ? +new Date(end) : Infinity
	const kept = Object.fromEntries(
		Object.entries(state.events).filter(
			([, e]) => !(t(e.start_at) < hi && (e.end_at === null || t(e.end_at) >= lo)),
		),
	)
	for (const e of data.events) kept[e.id] = e
	set({ events: overlay(kept), offline: false })
	persist()
}

export async function refresh() {
	try {
		const me = await api('GET', '/auth/me')
		set({ user: me.user, phase: 'ready' })
		api('GET', '/art').then((art) => set({ art }), () => {}) // optional; the drawings stand in
		await flush()
		await loadWindow(new Date(Date.now() - HOME_WINDOW))
	} catch (e) {
		if (e.status === 401) set({ phase: 'signed-out' })
		else if (retryable(e)) set({ offline: true, phase: state.user ? 'ready' : 'signed-out' })
		else throw e
	}
}

// --- account ------------------------------------------------------------------------------

async function signedIn(user) {
	if (state.user && state.user.id !== user.id) set({ pending: [], events: {} }) // a different person
	set({ user, phase: 'ready' })
	await refresh()
}

export async function login(username, password, code) {
	const { user } = await api('POST', '/auth/login', { username, password, code })
	await signedIn(user)
}

// --- passkeys ---------------------------------------------------------------------------------

export const passkeysSupported = () => browserSupportsWebAuthn()
export const passkeyAutofillSupported = () => browserSupportsWebAuthnAutofill()
export const cancelPasskey = () => WebAuthnAbortService.cancelCeremony()

/** True when someone closed the Face ID / passkey prompt: not worth an error message. */
export const passkeyCancelled = (e) => e?.name === 'NotAllowedError' || e?.name === 'AbortError' || e?.code === 'ERROR_CEREMONY_ABORTED'

/** Sign in with a passkey. With autofill, the phone offers it from the username field's suggestions. */
export async function passkeyLogin({ autofill = false } = {}) {
	const { flow, options } = await api('POST', '/auth/passkeys/login/options')
	const credential = await startAuthentication({ optionsJSON: options, useBrowserAutofill: autofill })
	const { user } = await api('POST', '/auth/passkeys/login', { flow, credential })
	await signedIn(user)
}

/** Make a passkey for the signed-in account on this phone (or in its password manager). */
export async function addPasskey(code) {
	const { flow, options } = await api('POST', '/auth/passkeys/register/options', { code })
	const credential = await startRegistration({ optionsJSON: options })
	return api('POST', '/auth/passkeys/register', { flow, credential })
}

export async function listPasskeys() {
	return (await api('GET', '/auth/passkeys')).passkeys
}

export async function removePasskey(id) {
	await api('DELETE', `/auth/passkeys/${encodeURIComponent(id)}`)
}

export async function logout() {
	try {
		await api('POST', '/auth/logout')
	} catch {
		// signed out already, or offline: the local data goes either way
	}
	localStorage.removeItem(CACHE_KEY)
	set({ phase: 'signed-out', user: null, events: {}, pending: [], toast: null, art: {} })
}

export async function listSessions() {
	return (await api('GET', '/auth/sessions')).sessions
}

export async function endSession(id) {
	await api('DELETE', `/auth/sessions/${id}`)
}

// --- keeping current ------------------------------------------------------------------------

export function start() {
	refresh()
	const wake = () => {
		if (document.visibilityState === 'visible' && state.phase === 'ready') refresh()
	}
	document.addEventListener('visibilitychange', wake)
	window.addEventListener('online', wake)
	setInterval(wake, REFRESH_MS)
}
