import { useEffect, useState } from 'react'
import { Choice, Sheet, When } from './ui'
import { amount, DAY, iso, MINUTE, ML_PER_OZ, span, t, toLocalInput, fromLocalInput, clock, useNow, whenToDate } from '../lib/time'
import { lastSide } from '../lib/derive'
import {
	addPasskey,
	endSession,
	getState,
	listPasskeys,
	listSessions,
	logout,
	makeEvent,
	passkeyCancelled,
	passkeysSupported,
	remove,
	removePasskey,
	save,
	setPrefs,
	useStore,
} from '../lib/store'

const OPPOSITE = { left: 'right', right: 'left', both: 'left' }
const SIDE_WORD = { left: 'left', right: 'right', both: 'both sides' }

function NoteField({ value, onChange }) {
	const [open, setOpen] = useState(Boolean(value))
	if (!open)
		return (
			<button type="button" className="ghost add-note" onClick={() => setOpen(true)}>
				Add a note
			</button>
		)
	return (
		<label className="field">
			<span>Note</span>
			<input type="text" maxLength={500} value={value} onChange={(e) => onChange(e.target.value)} autoFocus />
		</label>
	)
}

function Amount({ unit, value, onChange }) {
	const step = unit === 'oz' ? 0.5 : 10
	const presets = unit === 'oz' ? [1, 2, 3, 4, 5] : [30, 60, 90, 120, 150]
	const min = step
	return (
		<div className="amount">
			<div className="amount-dial">
				<button type="button" className="round" aria-label={`${step} ${unit} less`} onClick={() => onChange(Math.max(min, +(value - step).toFixed(1)))}>
					−
				</button>
				<output className="amount-value" aria-live="polite">
					{value}
					<small>{unit}</small>
				</output>
				<button type="button" className="round" aria-label={`${step} ${unit} more`} onClick={() => onChange(+(value + step).toFixed(1))}>
					+
				</button>
			</div>
			<Choice label="Amount" options={presets.map((p) => [p, `${p}`])} value={value} onChange={onChange} />
		</div>
	)
}

export function FeedSheet({ onClose, list }) {
	const { prefs } = useStore()
	const unit = prefs.unit
	const [method, setMethod] = useState(prefs.feedMethod)
	const [bottle, setBottle] = useState(unit === 'oz' ? prefs.bottleOz : prefs.bottleMl)
	const [milk, setMilk] = useState(prefs.milk)
	const previous = lastSide(list)
	const [side, setSide] = useState(previous ? OPPOSITE[previous] : 'left')
	const [minutes, setMinutes] = useState(null)
	const [when, setWhen] = useState({ ago: 0 })
	const [note, setNote] = useState('')

	function submit(e) {
		e.preventDefault()
		const at = whenToDate(when)
		if (method === 'bottle') {
			const ml = unit === 'oz' ? bottle * ML_PER_OZ : bottle
			setPrefs({ feedMethod: 'bottle', milk, ...(unit === 'oz' ? { bottleOz: bottle } : { bottleMl: bottle }) })
			save(
				makeEvent('feed', { start_at: iso(at), details: { method: 'bottle', amount_ml: Math.round(ml * 10) / 10, milk }, note }),
				`Logged a ${amount(ml, unit)} bottle`,
			)
		} else if (minutes) {
			setPrefs({ feedMethod: 'breast' })
			save(
				makeEvent('feed', {
					start_at: iso(at - minutes * MINUTE),
					end_at: iso(at),
					details: { method: 'breast', side },
					note,
				}),
				`Logged ${minutes} minutes of nursing`,
			)
		} else {
			setPrefs({ feedMethod: 'breast' })
			save(makeEvent('feed', { start_at: iso(at), details: { method: 'breast', side }, note }), 'Nursing timer started')
		}
		onClose()
	}

	const label = method === 'bottle' ? 'Log bottle' : minutes ? `Log ${minutes} minutes` : 'Start timer'
	return (
		<Sheet title="Feed" onClose={onClose} tone="feed">
			<form onSubmit={submit} className="sheet-body">
				<Choice
					label="How"
					size="big"
					options={[
						['bottle', 'Bottle'],
						['breast', 'Nursing'],
					]}
					value={method}
					onChange={setMethod}
				/>
				{method === 'bottle' ? (
					<>
						<Amount unit={unit} value={bottle} onChange={setBottle} />
						<Choice
							label="Milk"
							options={[
								['formula', 'Formula'],
								['breast', 'Breast milk'],
							]}
							value={milk}
							onChange={setMilk}
						/>
						<When value={when} onChange={setWhen} />
					</>
				) : (
					<>
						<div>
							<Choice
								label="Side"
								size="big"
								options={[
									['left', 'Left'],
									['right', 'Right'],
									['both', 'Both'],
								]}
								value={side}
								onChange={setSide}
							/>
							{previous && <p className="hint">Last time: {SIDE_WORD[previous]}</p>}
						</div>
						<fieldset className="when">
							<legend>Already finished? How long</legend>
							<Choice
								label="Minutes"
								options={[5, 10, 15, 20, 30, 45].map((m) => [m, `${m}m`])}
								value={minutes}
								onChange={(m) => setMinutes(minutes === m ? null : m)}
							/>
						</fieldset>
						<When value={when} onChange={setWhen} label={minutes ? 'Finished' : 'Started'} />
					</>
				)}
				<NoteField value={note} onChange={setNote} />
				<button type="submit" className="primary">
					{label}
				</button>
			</form>
		</Sheet>
	)
}

export function SleepSheet({ onClose }) {
	const now = useNow()
	const [past, setPast] = useState(false)
	const [when, setWhen] = useState({ ago: 0 })
	const [from, setFrom] = useState(() => toLocalInput(Date.now() - 60 * MINUTE))
	const [to, setTo] = useState(() => toLocalInput(Date.now()))
	const start = fromLocalInput(from)
	const end = fromLocalInput(to)
	const length = start && end ? end - start : 0
	const problem = !start || !end ? 'Pick both times.' : length <= 0 ? 'Waking up comes after falling asleep.' : length > 2 * DAY ? 'That’s more than 48 hours. Check the dates.' : null

	function submit(e) {
		e.preventDefault()
		if (past) {
			if (problem) return
			save(makeEvent('sleep', { start_at: iso(start), end_at: iso(end) }), `Logged ${span(length)} of sleep`)
		} else {
			save(makeEvent('sleep', { start_at: iso(whenToDate(when)) }), 'Sleep timer started')
		}
		onClose()
	}

	return (
		<Sheet title="Sleep" onClose={onClose} tone="sleep">
			<form onSubmit={submit} className="sheet-body">
				<Choice
					label="Kind of entry"
					size="big"
					options={[
						[false, 'Asleep now'],
						[true, 'A past sleep'],
					]}
					value={past}
					onChange={setPast}
				/>
				{past ? (
					<>
						<label className="field">
							<span>Fell asleep</span>
							<input type="datetime-local" value={from} max={toLocalInput(now)} onChange={(e) => setFrom(e.target.value)} />
						</label>
						<label className="field">
							<span>Woke up</span>
							<input type="datetime-local" value={to} max={toLocalInput(now)} onChange={(e) => setTo(e.target.value)} />
						</label>
						<p className={problem ? 'hint warn' : 'hint'}>{problem ?? `${span(length)} of sleep`}</p>
					</>
				) : (
					<When value={when} onChange={setWhen} label="Fell asleep" />
				)}
				<button type="submit" className="primary" disabled={past && Boolean(problem)}>
					{past ? 'Log sleep' : 'Start sleep timer'}
				</button>
			</form>
		</Sheet>
	)
}

export function DiaperSheet({ onClose }) {
	const [when, setWhen] = useState({ ago: 0 })
	const [note, setNote] = useState('')
	function log(wet, dirty, word) {
		save(makeEvent('diaper', { start_at: iso(whenToDate(when)), details: { wet, dirty }, note }), `Logged a ${word} diaper`)
		onClose()
	}
	return (
		<Sheet title="Diaper" onClose={onClose} tone="diaper">
			<div className="sheet-body">
				<When value={when} onChange={setWhen} />
				<NoteField value={note} onChange={setNote} />
				<div className="diaper-buttons">
					<button type="button" className="primary" onClick={() => log(true, false, 'wet')}>
						Wet
					</button>
					<button type="button" className="primary" onClick={() => log(false, true, 'dirty')}>
						Dirty
					</button>
					<button type="button" className="primary" onClick={() => log(true, true, 'wet and dirty')}>
						Both
					</button>
				</div>
			</div>
		</Sheet>
	)
}

const TITLES = { feed: 'Edit feed', sleep: 'Edit sleep', diaper: 'Edit diaper' }

/** Change or delete anything already logged. */
export function EditSheet({ event, onClose }) {
	const { prefs } = useStore()
	const unit = prefs.unit
	const now = useNow()
	const d = event.details
	const timed = event.kind === 'sleep' || (event.kind === 'feed' && d.method === 'breast')
	const [from, setFrom] = useState(toLocalInput(t(event.start_at)))
	const [to, setTo] = useState(event.end_at && timed ? toLocalInput(t(event.end_at)) : '')
	// the amount as shown (rounded to the dial's steps); unchanged, the stored amount is kept exactly
	const shownAmount = unit === 'oz' ? Math.round(((d.amount_ml ?? 60) / ML_PER_OZ) * 2) / 2 : Math.round(d.amount_ml ?? 60)
	const [bottle, setBottle] = useState(shownAmount)
	const [milk, setMilk] = useState(d.milk ?? null)
	const [side, setSide] = useState(d.side ?? 'left')
	const [wet, setWet] = useState(Boolean(d.wet))
	const [dirty, setDirty] = useState(Boolean(d.dirty))
	const [note, setNote] = useState(event.note ?? '')

	const start = fromLocalInput(from)
	const end = fromLocalInput(to)
	let problem = null
	if (!start) problem = 'Pick a time.'
	else if (start > now + MINUTE) problem = 'That time is in the future.'
	else if (end && end < start) problem = 'The end is before the start.'
	else if (end && end - start > 2 * DAY) problem = 'That’s more than 48 hours. Check the dates.'
	else if (event.kind === 'diaper' && !wet && !dirty) problem = 'Pick wet, dirty or both.'

	function submit(e) {
		e.preventDefault()
		if (problem) return
		let details = d
		if (event.kind === 'feed' && d.method === 'bottle') {
			const amountMl = bottle === shownAmount ? d.amount_ml : unit === 'oz' ? bottle * ML_PER_OZ : bottle
			details = { method: 'bottle', amount_ml: Math.round(amountMl * 10) / 10, ...(milk ? { milk } : {}) }
		} else if (event.kind === 'feed') details = { method: 'breast', side }
		else if (event.kind === 'diaper') details = { wet, dirty }
		save({ ...event, start_at: iso(start), end_at: timed ? (end ? iso(end) : null) : iso(start), details, note: note.trim() || null }, 'Saved changes')
		onClose()
	}

	return (
		<Sheet title={TITLES[event.kind]} onClose={onClose} tone={event.kind}>
			<form onSubmit={submit} className="sheet-body">
				{event.kind === 'feed' && d.method === 'bottle' && (
					<>
						<Amount unit={unit} value={bottle} onChange={setBottle} />
						<Choice label="Milk" options={[['formula', 'Formula'], ['breast', 'Breast milk']]} value={milk} onChange={setMilk} />
					</>
				)}
				{event.kind === 'feed' && d.method === 'breast' && (
					<Choice label="Side" size="big" options={[['left', 'Left'], ['right', 'Right'], ['both', 'Both']]} value={side} onChange={setSide} />
				)}
				{event.kind === 'diaper' && (
					<div className="choice big" role="group" aria-label="What was in it">
						<button type="button" aria-pressed={wet} onClick={() => setWet(!wet)}>Wet</button>
						<button type="button" aria-pressed={dirty} onClick={() => setDirty(!dirty)}>Dirty</button>
					</div>
				)}
				<label className="field">
					<span>{timed ? 'Started' : 'Time'}</span>
					<input type="datetime-local" value={from} onChange={(e) => setFrom(e.target.value)} />
				</label>
				{timed && (
					<label className="field">
						<span>Ended</span>
						<input type="datetime-local" value={to} onChange={(e) => setTo(e.target.value)} />
						{!to && <small className="hint">Still running. Set a time to stop it.</small>}
					</label>
				)}
				<label className="field">
					<span>Note</span>
					<input type="text" maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
				</label>
				{problem && <p className="hint warn">{problem}</p>}
				<p className="hint">
					Logged by {event.created_by ?? 'someone'}
					{event.updated_by && event.updated_by !== event.created_by ? `, changed by ${event.updated_by}` : ''}
				</p>
				<div className="row-actions">
					<button
						type="button"
						className="danger"
						onClick={() => {
							remove(event, `Deleted the ${event.kind === 'feed' ? 'feed' : event.kind} from ${clock(t(event.start_at))}`)
							onClose()
						}}
					>
						Delete
					</button>
					<button type="submit" className="primary" disabled={Boolean(problem)}>
						Save changes
					</button>
				</div>
			</form>
		</Sheet>
	)
}

const whenFmt = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })

/** Every phone signed in to either account, so an unfamiliar one can be signed out at once. */
function Devices() {
	const [sessions, setSessions] = useState(null)
	const [error, setError] = useState(null)
	const [round, setRound] = useState(0)
	useEffect(() => {
		let live = true
		listSessions()
			.then((list) => live && setSessions(list))
			.catch((e) => live && setError(e.status === 0 ? 'No connection.' : e.message))
		return () => {
			live = false
		}
	}, [round])
	async function end(id) {
		try {
			await endSession(id)
			setRound(round + 1)
		} catch (e) {
			setError(e.message)
		}
	}
	return (
		<section className="settings-group" aria-labelledby="devices-label">
			<h3 id="devices-label" className="group-title">Signed-in phones</h3>
			{error && <p className="hint warn">{error}</p>}
			{sessions === null && !error && <p className="hint">Loading…</p>}
			{sessions && (
				<ul className="devices">
					{sessions.map((s) => (
						<li key={s.id}>
							<span>
								<span className="device-name">{s.name}: {s.device}</span>
								<span className="hint">
									{s.current ? 'This phone' : `Last used ${whenFmt.format(t(s.last_used_at))}`}, signed in {whenFmt.format(t(s.signed_in_at))}
								</span>
							</span>
							{!s.current && (
								<button type="button" className="secondary small" onClick={() => end(s.id)}>
									Sign out
								</button>
							)}
						</li>
					))}
				</ul>
			)}
			<p className="hint">Don’t recognize one? Sign it out, then change that account’s password on the server.</p>
		</section>
	)
}

const PASSKEY_ERRORS = {
	ERROR_AUTHENTICATOR_PREVIOUSLY_REGISTERED: 'This phone (or password manager) already has a passkey for your account.',
	ERROR_INVALID_DOMAIN: 'Passkeys only work at the real address, https://b612.letsfriggen.party.',
}

function Passkeys() {
	const { user } = useStore()
	const [keys, setKeys] = useState(null)
	const [error, setError] = useState(null)
	const [round, setRound] = useState(0)
	const [adding, setAdding] = useState(false)
	const [code, setCode] = useState('')
	const [status, setStatus] = useState(null)
	const [busy, setBusy] = useState(false)
	const supported = passkeysSupported()

	useEffect(() => {
		let live = true
		listPasskeys()
			.then((list) => live && setKeys(list))
			.catch((e) => live && setError(e.status === 0 ? 'No connection.' : e.message))
		return () => {
			live = false
		}
	}, [round])

	async function add(e) {
		e.preventDefault()
		setBusy(true)
		setStatus('Follow your phone’s prompt (Face ID, fingerprint, or your password manager).')
		try {
			await addPasskey(code.replace(/\s/g, ''))
			setStatus('Passkey added. Next time, tap “Sign in with a passkey”.')
			setAdding(false)
			setRound((r) => r + 1)
		} catch (err) {
			setStatus(passkeyCancelled(err) ? null : PASSKEY_ERRORS[err.code] ?? err.message)
		} finally {
			setCode('')
			setBusy(false)
		}
	}

	async function drop(k) {
		if (!window.confirm(`Remove ${k.account}’s passkey in ${k.name}? Also delete it from that phone or password manager.`)) return
		try {
			await removePasskey(k.id)
			setRound((r) => r + 1)
		} catch (err) {
			setError(err.message)
		}
	}

	return (
		<section className="settings-group" aria-labelledby="passkeys-label">
			<h3 id="passkeys-label" className="group-title">Passkeys</h3>
			<p className="hint">
				Sign in with Face ID, a fingerprint or a password manager like Bitwarden instead of the password and code. A passkey
				works only on this site, so it can’t be phished.
			</p>
			{error && <p className="hint warn">{error}</p>}
			{keys && keys.length > 0 && (
				<ul className="devices">
					{keys.map((k) => (
						<li key={k.id}>
							<span>
								<span className="device-name">{k.account}: {k.name}</span>
								<span className="hint">
									Added {whenFmt.format(t(k.created_at))}
									{k.last_used_at ? `, last used ${whenFmt.format(t(k.last_used_at))}` : ', not used yet'}
								</span>
							</span>
							<button type="button" className="secondary small" onClick={() => drop(k)}>
								Remove
							</button>
						</li>
					))}
				</ul>
			)}
			{!supported && <p className="hint">This browser can’t make passkeys.</p>}
			{supported && !adding && (
				<button type="button" className="secondary" onClick={() => { setAdding(true); setStatus(null) }}>
					Add a passkey for {user?.name}
				</button>
			)}
			{supported && adding && (
				<form onSubmit={add} className="passkey-add">
					<label className="field">
						<span>To confirm it’s you: the code from your authenticator app</span>
						<input
							inputMode="numeric"
							autoComplete="one-time-code"
							pattern="[0-9 ]*"
							maxLength={7}
							required
							value={code}
							onChange={(e) => setCode(e.target.value)}
						/>
					</label>
					<div className="row-buttons">
						<button type="submit" className="primary" disabled={busy}>
							Continue
						</button>
						<button type="button" className="ghost" onClick={() => { setAdding(false); setStatus(null) }}>
							Cancel
						</button>
					</div>
				</form>
			)}
			{status && <p className="hint" role="status">{status}</p>}
		</section>
	)
}

export function SettingsSheet({ onClose }) {
	const { prefs, user } = useStore()

	return (
		<Sheet title="Settings" onClose={onClose} art="settings">
			<div className="sheet-body">
				<fieldset className="when">
					<legend>Bottle amounts in</legend>
					<Choice
						label="Units"
						options={[
							['oz', 'Ounces'],
							['ml', 'Milliliters'],
						]}
						value={prefs.unit}
						onChange={(unit) => setPrefs({ unit })}
					/>
					<small className="hint">This phone only.</small>
				</fieldset>
				<Passkeys />
				<Devices />
				<div className="settings-group">
					<p className="hint">Signed in as {user?.name}. {getState().pending.length ? 'Some entries are still waiting to send; signing out drops them.' : ''}</p>
					<button type="button" className="secondary" onClick={() => { logout(); onClose() }}>
						Sign out
					</button>
				</div>
			</div>
		</Sheet>
	)
}
