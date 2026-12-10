import { useEffect, useRef, useState } from 'react'
import { clock, toLocalInput, MINUTE, t, useNow } from '../lib/time'
import { describe } from '../lib/derive'
import { dismissToast, isRunning, useStore } from '../lib/store'

/** The illustration for a slot if one is set up and loads; otherwise `fallback` (or nothing). */
export function Art({ slot, className = '', fallback = null }) {
	const { art } = useStore()
	const [failed, setFailed] = useState(null)
	const src = art[slot]
	if (!src || failed === src) return fallback
	return <img className={`art art-${slot} ${className}`} src={src} alt="" onError={() => setFailed(src)} />
}

/** A panel that rises from the bottom. Closes on the backdrop, the Close button or Escape. */
export function Sheet({ title, onClose, children, tone, art }) {
	const slot = art ?? (tone && tone !== 'none' ? tone : null)
	const panel = useRef(null)
	useEffect(() => {
		const onKey = (e) => e.key === 'Escape' && onClose()
		document.addEventListener('keydown', onKey)
		panel.current?.focus()
		return () => document.removeEventListener('keydown', onKey)
	}, [onClose])
	return (
		<div className="sheet-backdrop" onClick={onClose}>
			<section
				className={`sheet tone-${tone ?? 'none'}`}
				role="dialog"
				aria-modal="true"
				aria-label={title}
				tabIndex={-1}
				ref={panel}
				onClick={(e) => e.stopPropagation()}
			>
				{slot && <Art slot={slot} className="sheet-art" />}
				<header className="sheet-head">
					<h2>{title}</h2>
					<button type="button" className="ghost" onClick={onClose}>
						Close
					</button>
				</header>
				{children}
			</section>
		</div>
	)
}

/** Choose one of a few options; the chosen one is pressed. */
export function Choice({ options, value, onChange, label, size }) {
	return (
		<div className={`choice ${size ?? ''}`} role="group" aria-label={label}>
			{options.map(([v, text]) => (
				<button
					key={String(v)}
					type="button"
					aria-pressed={value === v}
					onClick={() => onChange(v)}
				>
					{text}
				</button>
			))}
		</div>
	)
}

const AGO = [
	[0, 'Now'],
	[5, '5m ago'],
	[15, '15m ago'],
	[30, '30m ago'],
]

/** When something happened: now, a few minutes ago, or a time picked on the clock.
 *  value: { ago: minutes } or { at: 'YYYY-MM-DDTHH:MM' } */
export function When({ value, onChange, label = 'When' }) {
	const picking = value.at !== undefined
	const now = useNow()
	return (
		<fieldset className="when">
			<legend>{label}</legend>
			<div className="choice wrap" role="group" aria-label={label}>
				{AGO.map(([minutes, text]) => (
					<button key={minutes} type="button" aria-pressed={value.ago === minutes} onClick={() => onChange({ ago: minutes })}>
						{text}
					</button>
				))}
				<button
					type="button"
					aria-pressed={picking}
					onClick={() => onChange({ at: toLocalInput(Date.now() - (value.ago ?? 0) * MINUTE) })}
				>
					Earlier…
				</button>
			</div>
			{picking && (
				<input
					type="datetime-local"
					aria-label={`${label}: date and time`}
					value={value.at}
					max={toLocalInput(now)}
					onChange={(e) => onChange({ at: e.target.value })}
				/>
			)}
		</fieldset>
	)
}

export function KindMark({ kind }) {
	if (kind === 'feed')
		return (
			<svg className="mark feed" viewBox="0 0 24 24" aria-hidden="true">
				<path d="M12 3 C15 8 18 11 18 15 A6 6 0 0 1 6 15 C6 11 9 8 12 3Z" />
			</svg>
		)
	if (kind === 'sleep')
		return (
			<svg className="mark sleep" viewBox="0 0 24 24" aria-hidden="true">
				<path d="M12 2 Q13.6 10.4 22 12 Q13.6 13.6 12 22 Q10.4 13.6 2 12 Q10.4 10.4 12 2Z" />
			</svg>
		)
	return (
		<svg className="mark diaper" viewBox="0 0 24 24" aria-hidden="true">
			<path d="M3 7 H21 V10 C21 15 17 19 12 19 C7 19 3 15 3 10Z" />
		</svg>
	)
}

/** One logged thing, as a tappable row. */
export function EventRow({ event, unit, now, onOpen, aside }) {
	const { title, detail } = describe(event, unit, now)
	return (
		<li>
			<button type="button" className={`row kind-${event.kind}`} onClick={() => onOpen(event)}>
				<KindMark kind={event.kind} />
				<span className="row-main">
					<span className="row-title">{title}</span>
					<span className="row-detail">{detail}</span>
					{aside && <span className="row-aside">{aside}</span>}
				</span>
				<span className="row-side">
					<span className="row-time">{isRunning(event) ? 'Now' : clock(t(event.start_at))}</span>
					<span className="row-who">{event.pending ? 'Sending…' : event.created_by}</span>
				</span>
			</button>
		</li>
	)
}

export function Toast({ toast }) {
	useEffect(() => {
		if (!toast) return
		const id = setTimeout(dismissToast, 6000)
		return () => clearTimeout(id)
	}, [toast])
	if (!toast) return null
	return (
		<div className="toast" role="status">
			<span>{toast.message}</span>
			{toast.undo && (
				<button
					type="button"
					onClick={() => {
						toast.undo()
						dismissToast()
					}}
				>
					Undo
				</button>
			)}
		</div>
	)
}
