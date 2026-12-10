import { amount, span, t } from './time'
import { isInstant, isRunning } from './store'

/** Newest first. */
export function sorted(events) {
	return Object.values(events).sort((a, b) => t(b.start_at) - t(a.start_at))
}

export const latest = (list, kind) => list.find((e) => e.kind === kind) ?? null
export const running = (list) => list.filter(isRunning)

const SIDES = { left: 'Left side', right: 'Right side', both: 'Both sides' }
const MILK = { breast: 'breast milk', formula: 'formula' }

/** { title, detail } in plain words. */
export function describe(e, unit, now = Date.now()) {
	const length = e.end_at ? span(t(e.end_at) - t(e.start_at)) : null
	if (e.kind === 'feed' && e.details.method === 'bottle') {
		const milk = e.details.milk ? ` ${MILK[e.details.milk]}` : ''
		return { title: 'Bottle', detail: `${amount(e.details.amount_ml, unit)}${milk}` }
	}
	if (e.kind === 'feed') {
		const side = SIDES[e.details.side]
		return { title: 'Nursing', detail: length ? `${side}, ${length}` : `${side}, ${span(now - t(e.start_at))} so far` }
	}
	if (e.kind === 'sleep') {
		return { title: 'Sleep', detail: length ?? `${span(now - t(e.start_at))} so far` }
	}
	const { wet, dirty } = e.details
	return { title: 'Diaper', detail: wet && dirty ? 'Wet and dirty' : wet ? 'Wet' : 'Dirty' }
}

/** Totals for events in [from, to): sleep is counted only for the part inside the span. */
export function totals(list, from, to) {
	const out = { feeds: 0, bottleMl: 0, nursingMs: 0, diapers: 0, wet: 0, dirty: 0, sleepMs: 0 }
	for (const e of list) {
		const s = t(e.start_at)
		const end = e.end_at ? t(e.end_at) : Math.min(Date.now(), to)
		if (e.kind === 'sleep') {
			out.sleepMs += Math.max(0, Math.min(end, to) - Math.max(s, from))
			continue
		}
		if (s < from || s >= to) continue
		if (e.kind === 'feed') {
			out.feeds += 1
			if (isInstant(e)) out.bottleMl += e.details.amount_ml
			else out.nursingMs += end - s
		} else if (e.kind === 'diaper') {
			out.diapers += 1
			if (e.details.wet) out.wet += 1
			if (e.details.dirty) out.dirty += 1
		}
	}
	return out
}

/** The side used at the most recent nursing session, if any. */
export function lastSide(list) {
	return list.find((e) => e.kind === 'feed' && e.details.method === 'breast')?.details.side ?? null
}
