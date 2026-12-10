// Figures for a span of time, the way a pediatrician asks for them: per day, plus gaps and longest
// stretches. Everything here is plain arithmetic on the entries the phone already has.
import { DAY, ML_PER_OZ, amount, dayKey, span, startOfDay, t } from './time'

// the same rule as store.js, kept here so this file has no browser-only dependencies
const isRunning = (e) => e.end_at === null && e.kind !== 'diaper' && !(e.kind === 'feed' && e.details.method === 'bottle')

const ONE_DECIMAL = (n) => Math.round(n * 10) / 10

/** The ranges offered, newest last. `from` is a calendar-day start except for the 24-hour view. */
export const RANGES = [
	['24h', 'Day'],
	['3', '3 days'],
	['7', 'Week'],
	['14', '2 weeks'],
	['30', 'Month'],
]

export function rangeStart(key, now = Date.now()) {
	if (key === '24h') return now - DAY
	return +startOfDay(now - (Number(key) - 1) * DAY)
}

const inRange = (e, from, to) => t(e.start_at) >= from && t(e.start_at) < to

/** Sleep counted only for the part inside [from, to); a running sleep counts up to now. */
function clippedSleep(e, from, to, now) {
	const s = t(e.start_at)
	const end = e.end_at ? t(e.end_at) : now
	return Math.max(0, Math.min(end, to) - Math.max(s, from))
}

/** When the entries begin well after `from` (a newborn's first week), averages start there instead. */
export function firstEntry(all, from, to) {
	const starts = all.filter((e) => inRange(e, from, to)).map((e) => t(e.start_at))
	return starts.length ? Math.min(...starts) : null
}

const LATE_START = 12 * 3600e3

export function summarize(all, from, to, now = Date.now()) {
	to = Math.min(to, now)
	const first = firstEntry(all, from, to)
	const countFrom = first !== null && first - from > LATE_START ? first : from
	const days = Math.max((to - countFrom) / DAY, 1 / 24) // elapsed days, so "per day" is fair for a part day
	const feeds = all.filter((e) => e.kind === 'feed' && inRange(e, from, to)).sort((a, b) => t(a.start_at) - t(b.start_at))
	const bottles = feeds.filter((e) => e.details.method === 'bottle')
	const nursing = feeds.filter((e) => e.details.method === 'breast')
	const nursed = nursing.filter((e) => !isRunning(e))
	const diapers = all.filter((e) => e.kind === 'diaper' && inRange(e, from, to))
	const sleeps = all.filter((e) => e.kind === 'sleep' && clippedSleep(e, from, to, now) > 0)

	const gaps = feeds.slice(1).map((e, i) => t(e.start_at) - t(feeds[i].start_at))
	const bottleMl = bottles.reduce((n, e) => n + e.details.amount_ml, 0)
	const milkMl = (kind) => bottles.filter((e) => e.details.milk === kind).reduce((n, e) => n + e.details.amount_ml, 0)
	const nursingMs = nursed.reduce((n, e) => n + (t(e.end_at) - t(e.start_at)), 0)
	const sides = { left: 0, right: 0, both: 0 }
	for (const e of nursing) sides[e.details.side] += 1
	const sleepMs = sleeps.reduce((n, e) => n + clippedSleep(e, from, to, now), 0)
	const finished = sleeps.filter((e) => e.end_at)
	const lastDirty = diapers.filter((e) => e.details.dirty).map((e) => t(e.start_at)).sort((a, b) => b - a)[0] ?? null

	return {
		from,
		to,
		countFrom,
		days,
		feeds: feeds.length,
		feedsPerDay: ONE_DECIMAL(feeds.length / days),
		avgGapMs: gaps.length ? gaps.reduce((a, b) => a + b, 0) / gaps.length : null,
		longestGapMs: gaps.length ? Math.max(...gaps) : null,
		bottles: bottles.length,
		bottleMl,
		bottleMlPerDay: bottleMl / days,
		bottleMlEach: bottles.length ? bottleMl / bottles.length : null,
		formulaMl: milkMl('formula'),
		breastMilkMl: milkMl('breast'),
		nursing: nursing.length,
		nursingMs,
		nursingAvgMs: nursed.length ? nursingMs / nursed.length : null,
		sides,
		diapers: diapers.length,
		wet: diapers.filter((e) => e.details.wet).length,
		dirty: diapers.filter((e) => e.details.dirty).length,
		wetPerDay: ONE_DECIMAL(diapers.filter((e) => e.details.wet).length / days),
		dirtyPerDay: ONE_DECIMAL(diapers.filter((e) => e.details.dirty).length / days),
		lastDirty,
		sleepMs,
		sleepPerDayMs: sleepMs / days,
		longestSleepMs: finished.length ? Math.max(...finished.map((e) => t(e.end_at) - t(e.start_at))) : null,
	}
}

/** One row per calendar day in the range, newest first. */
export function daily(all, from, to, now = Date.now()) {
	const rows = []
	const first = firstEntry(all, from, to)
	if (first === null) return rows
	for (let day = +startOfDay(Math.min(to, now) - 1); day + DAY > Math.max(from, first); day = +startOfDay(day - DAY / 2)) {
		const s = summarize(all, Math.max(day, from), Math.min(day + DAY, to), now)
		rows.push({ key: dayKey(day), ...s })
	}
	return rows
}

const SIDE = { left: 'left', right: 'right', both: 'both' }

/** Plain words to read out or paste into a message to the doctor. */
export function summaryText(s, unit, label, now = Date.now()) {
	const lines = [`B-612 summary: ${label} (${new Date(s.from).toLocaleDateString()} to ${new Date(Math.min(s.to, now)).toLocaleDateString()})`]
	if (s.countFrom > s.from) lines.push(`Entries start ${new Date(s.countFrom).toLocaleDateString()}, so daily figures cover the ${ONE_DECIMAL(s.days)} days since.`)
	lines.push('')
	lines.push(`Feeds: ${s.feeds} (${s.feedsPerDay} a day)`)
	if (s.avgGapMs) lines.push(`  Time between feeds: ${span(s.avgGapMs)} on average, longest ${span(s.longestGapMs)}`)
	if (s.bottles) {
		lines.push(`  Bottles: ${s.bottles}, ${amount(s.bottleMl, unit)} in all, about ${amount(s.bottleMlPerDay, unit)} a day, ${amount(s.bottleMlEach, unit)} each`)
		if (s.formulaMl && s.breastMilkMl) lines.push(`    formula ${amount(s.formulaMl, unit)}, breast milk ${amount(s.breastMilkMl, unit)}`)
	}
	if (s.nursing) {
		const sides = Object.entries(s.sides).filter(([, n]) => n).map(([k, n]) => `${SIDE[k]} ${n}`).join(', ')
		lines.push(`  Nursing: ${s.nursing} sessions${s.nursingAvgMs ? `, ${span(s.nursingAvgMs)} on average` : ''} (${sides})`)
	}
	lines.push(`Diapers: ${s.diapers}, ${s.wet} wet (${s.wetPerDay} a day), ${s.dirty} dirty (${s.dirtyPerDay} a day)`)
	lines.push(`Sleep: ${span(s.sleepPerDayMs)} a day${s.longestSleepMs ? `, longest stretch ${span(s.longestSleepMs)}` : ''}`)
	return lines.join('\n')
}

const pad = (n) => String(n).padStart(2, '0')
const localDate = (ms) => {
	const d = new Date(ms)
	return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}
const localTime = (ms) => {
	const d = new Date(ms)
	return `${pad(d.getHours())}:${pad(d.getMinutes())}`
}
const cell = (v) => {
	if (v === null || v === undefined) return ''
	const s = String(v)
	// quote anything with a separator, quote or line break; a leading = + - @ would run as a formula in a spreadsheet
	const safe = /^[=+\-@]/.test(s) ? `'${s}` : s
	return /[",\r\n]/.test(safe) ? `"${safe.replace(/"/g, '""')}"` : safe
}

export const CSV_HEADER = ['date', 'start', 'end', 'minutes', 'type', 'method', 'amount_oz', 'amount_ml', 'milk', 'side', 'wet', 'dirty', 'note', 'logged_by']

/** Every entry that starts in [from, to), oldest first, in the phone's local time. */
export function entriesCsv(all, from, to) {
	const rows = all
		.filter((e) => inRange(e, from, to))
		.sort((a, b) => t(a.start_at) - t(b.start_at))
		.map((e) => {
			const s = t(e.start_at)
			const timed = e.end_at && e.end_at !== e.start_at
			const d = e.details ?? {}
			const ml = e.kind === 'feed' && d.method === 'bottle' ? d.amount_ml : null
			return [
				localDate(s),
				localTime(s),
				timed ? localTime(t(e.end_at)) : e.end_at ? '' : 'running',
				timed ? Math.round((t(e.end_at) - s) / 60_000) : '',
				e.kind,
				e.kind === 'feed' ? (d.method === 'bottle' ? 'bottle' : 'nursing') : '',
				ml === null ? '' : ONE_DECIMAL(ml / ML_PER_OZ),
				ml === null ? '' : Math.round(ml),
				d.milk ?? '',
				d.side ?? '',
				e.kind === 'diaper' ? (d.wet ? 'yes' : 'no') : '',
				e.kind === 'diaper' ? (d.dirty ? 'yes' : 'no') : '',
				e.note ?? '',
				e.created_by ?? '',
			]
		})
	return [CSV_HEADER, ...rows].map((r) => r.map(cell).join(',')).join('\r\n') + '\r\n'
}

export const csvName = (from, to) => `b612-${localDate(from)}-to-${localDate(to)}.csv`
