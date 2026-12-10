import { useEffect, useState } from 'react'

export const ML_PER_OZ = 29.5735
export const MINUTE = 60_000
export const HOUR = 60 * MINUTE
export const DAY = 24 * HOUR

/** UTC ISO text at second precision: the same shape the server stores, so strings compare. */
export function iso(d = new Date()) {
	return new Date(d).toISOString().replace(/\.\d{3}Z$/, 'Z')
}

export const t = (s) => Date.parse(s)

const clockFmt = new Intl.DateTimeFormat(undefined, { hour: 'numeric', minute: '2-digit' })
export const clock = (d) => clockFmt.format(new Date(d))

/** "45m", "2h 15m", "3h" */
export function span(ms) {
	const minutes = Math.max(0, Math.floor(ms / MINUTE))
	if (minutes < 60) return `${minutes}m`
	const h = Math.floor(minutes / 60)
	const m = minutes % 60
	return m ? `${h}h ${m}m` : `${h}h`
}

/** "12:04" or "1:20:33", for a running timer */
export function stopwatch(ms) {
	const total = Math.max(0, Math.floor(ms / 1000))
	const h = Math.floor(total / 3600)
	const m = Math.floor((total % 3600) / 60)
	const s = total % 60
	const pad = (n) => String(n).padStart(2, '0')
	return h ? `${h}:${pad(m)}:${pad(s)}` : `${m}:${pad(s)}`
}

export function ago(ms) {
	return ms < MINUTE ? 'just now' : `${span(ms)} ago`
}

export function startOfDay(d) {
	const x = new Date(d)
	x.setHours(0, 0, 0, 0)
	return x
}

export function dayKey(d) {
	const x = new Date(d)
	return `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}-${String(x.getDate()).padStart(2, '0')}`
}

const dayFmt = new Intl.DateTimeFormat(undefined, { weekday: 'long', month: 'short', day: 'numeric' })
export function dayLabel(key, now = new Date()) {
	if (key === dayKey(now)) return 'Today'
	if (key === dayKey(new Date(now - DAY))) return 'Yesterday'
	const [y, m, d] = key.split('-').map(Number)
	return dayFmt.format(new Date(y, m - 1, d))
}

/** For <input type="datetime-local">: local time, "2027-03-24T03:05" */
export function toLocalInput(d) {
	const x = new Date(d)
	const pad = (n) => String(n).padStart(2, '0')
	return `${x.getFullYear()}-${pad(x.getMonth() + 1)}-${pad(x.getDate())}T${pad(x.getHours())}:${pad(x.getMinutes())}`
}

export function fromLocalInput(value) {
	return value ? new Date(value) : null
}

/** The When picker's value ({ ago: minutes } or { at: local input text }) as a Date. */
export function whenToDate(value) {
	if (value.at !== undefined) return fromLocalInput(value.at) ?? new Date()
	return new Date(Date.now() - value.ago * MINUTE)
}

/** "3 oz", "2.5 oz", "90 ml" */
export function amount(ml, unit) {
	if (unit === 'ml') return `${Math.round(ml)} ml`
	const oz = Math.round((ml / ML_PER_OZ) * 10) / 10
	return `${oz} oz`
}

/** Re-render every `every` ms, so "2h 15m ago" stays true. */
export function useNow(every = 30_000) {
	const [now, setNow] = useState(() => Date.now())
	useEffect(() => {
		const id = setInterval(() => setNow(Date.now()), every)
		const onShow = () => setNow(Date.now())
		document.addEventListener('visibilitychange', onShow)
		return () => {
			clearInterval(id)
			document.removeEventListener('visibilitychange', onShow)
		}
	}, [every])
	return now
}
