import { useEffect, useMemo, useState } from 'react'
import { Art, Choice } from './ui'
import { RANGES, csvName, daily, entriesCsv, rangeStart, summarize, summaryText } from '../lib/report'
import { amount, ago, dayLabel, span, useNow } from '../lib/time'
import { loadWindow, useStore } from '../lib/store'

/** "Today", "Yesterday", else "Tue 12/8": short enough that six columns fit a phone. */
function shortDay(key, now) {
	const label = dayLabel(key, new Date(now))
	if (label === 'Today' || label === 'Yesterday') return label
	const [y, m, d] = key.split('-').map(Number)
	return new Date(y, m - 1, d).toLocaleDateString(undefined, { weekday: 'short', month: 'numeric', day: 'numeric' }).replace(',', '')
}

const LONG = { '24h': 'the last 24 hours', 3: 'the last 3 days', 7: 'the last 7 days', 14: 'the last 14 days', 30: 'the last 30 days' }

function Stat({ kind, label, value, detail }) {
	return (
		<div className={`glance-item kind-${kind}`}>
			<span className="glance-label">{label}</span>
			<span className="glance-value">{value}</span>
			{detail && <span className="glance-detail">{detail}</span>}
		</div>
	)
}

/** Share a file through the phone's share sheet (Save to Files, Mail, AirDrop...), else download it. */
async function shareFile(text, name) {
	const file = new File([text], name, { type: 'text/csv' })
	if (navigator.canShare?.({ files: [file] })) {
		try {
			await navigator.share({ files: [file], title: name })
			return 'Shared'
		} catch (e) {
			if (e.name === 'AbortError') return null
		}
	}
	const url = URL.createObjectURL(file)
	const a = Object.assign(document.createElement('a'), { href: url, download: name })
	document.body.append(a)
	a.click()
	a.remove()
	setTimeout(() => URL.revokeObjectURL(url), 10_000)
	return 'Downloaded'
}

async function shareText(text) {
	if (navigator.share) {
		try {
			await navigator.share({ text })
			return 'Shared'
		} catch (e) {
			if (e.name === 'AbortError') return null
		}
	}
	await navigator.clipboard.writeText(text)
	return 'Copied'
}

export function Summary({ list }) {
	const { prefs } = useStore()
	const unit = prefs.unit
	const now = useNow(60_000)
	const [range, setRange] = useState('7')
	const [status, setStatus] = useState('loading')
	const [note, setNote] = useState(null)
	const from = useMemo(() => rangeStart(range, now), [range, now])

	useEffect(() => {
		let live = true
		loadWindow(new Date(rangeStart(range)))
			.then(() => live && setStatus('ok'))
			.catch(() => live && setStatus('offline'))
		return () => {
			live = false
		}
	}, [range])

	const s = useMemo(() => summarize(list, from, now, now), [list, from, now])
	const days = useMemo(() => (range === '24h' ? [] : daily(list, from, now, now)), [list, from, now, range])

	async function act(fn) {
		try {
			const done = await fn()
			if (done) setNote(done)
		} catch {
			setNote('Couldn’t share from this phone.')
		}
	}

	const sides = Object.entries(s.sides).filter(([, n]) => n).map(([k, n]) => `${k} ${n}`).join(', ')
	return (
		<main className="summary">
			<Art slot="summary" className="summary-art" />
			<Choice
				label="Over the last"
				options={RANGES}
				value={range}
				onChange={(r) => {
					setStatus('loading')
					setNote(null)
					setRange(r)
				}}
			/>
			<p className="hint summary-span">
				{LONG[range][0].toUpperCase() + LONG[range].slice(1)}: {new Date(from).toLocaleDateString()} to now
				{status === 'loading' && ' · loading…'}
				{status === 'offline' && ' · no connection, showing what this phone has'}
			</p>
			{s.countFrom > s.from && (
				<p className="hint">Entries start {new Date(s.countFrom).toLocaleDateString()}, so the daily figures cover the {Math.round(s.days * 10) / 10} days since.</p>
			)}

			{status !== 'loading' && s.feeds + s.diapers === 0 && s.sleepMs === 0 && (
				<div className="empty">
					<Art slot="empty" className="empty-art" />
					<p className="hero-empty">Nothing logged in this range yet.</p>
				</div>
			)}

			<h2 className="summary-h">Feeding</h2>
			<div className="glance">
				<Stat kind="feed" label="Feeds a day" value={s.feedsPerDay} detail={`${s.feeds} in all`} />
				<Stat kind="feed" label="Between feeds" value={s.avgGapMs ? span(s.avgGapMs) : '—'} detail={s.longestGapMs ? `longest ${span(s.longestGapMs)}` : null} />
				{s.bottles > 0 && (
					<Stat kind="feed" label="Bottle a day" value={amount(s.bottleMlPerDay, unit)} detail={`${amount(s.bottleMlEach, unit)} each, ${s.bottles} bottles`} />
				)}
				{s.bottles > 0 && s.formulaMl > 0 && s.breastMilkMl > 0 && (
					<Stat kind="feed" label="Formula / breast milk" value={`${Math.round((100 * s.formulaMl) / s.bottleMl)}% / ${Math.round((100 * s.breastMilkMl) / s.bottleMl)}%`} detail={`${amount(s.formulaMl, unit)} / ${amount(s.breastMilkMl, unit)}`} />
				)}
				{s.nursing > 0 && (
					<Stat kind="feed" label="Nursing" value={s.nursingAvgMs ? span(s.nursingAvgMs) : '—'} detail={`average of ${s.nursing}; ${sides}`} />
				)}
			</div>

			<h2 className="summary-h">Diapers</h2>
			<div className="glance">
				<Stat kind="diaper" label="Wet a day" value={s.wetPerDay} detail={`${s.wet} in all`} />
				<Stat kind="diaper" label="Dirty a day" value={s.dirtyPerDay} detail={s.lastDirty ? `last ${ago(now - s.lastDirty)}` : `${s.dirty} in all`} />
			</div>

			<h2 className="summary-h">Sleep</h2>
			<div className="glance">
				<Stat kind="sleep" label="Sleep a day" value={span(s.sleepPerDayMs)} />
				<Stat kind="sleep" label="Longest stretch" value={s.longestSleepMs ? span(s.longestSleepMs) : '—'} />
			</div>

			{days.length > 1 && (
				<>
					<h2 className="summary-h">Day by day</h2>
					<div className="table-wrap">
						<table className="days">
							<thead>
								<tr>
									<th scope="col">Day</th>
									<th scope="col">Feeds</th>
									<th scope="col">Bottle</th>
									<th scope="col">Wet</th>
									<th scope="col">Dirty</th>
									<th scope="col">Sleep</th>
								</tr>
							</thead>
							<tbody>
								{days.map((d) => (
									<tr key={d.key}>
										<th scope="row">{shortDay(d.key, now)}</th>
										<td>{d.feeds}</td>
										<td>{d.bottleMl ? amount(d.bottleMl, unit) : '—'}</td>
										<td>{d.wet}</td>
										<td>{d.dirty}</td>
										<td>{span(d.sleepMs)}</td>
									</tr>
								))}
							</tbody>
						</table>
					</div>
				</>
			)}

			<div className="summary-actions">
				<button type="button" className="secondary" onClick={() => act(() => shareText(summaryText(s, unit, LONG[range], now)))}>
					Share summary
				</button>
				<button type="button" className="secondary" onClick={() => act(() => shareFile(entriesCsv(list, from, now), csvName(from, now)))}>
					Export CSV
				</button>
				{note && <p className="hint">{note}</p>}
				<p className="hint">The CSV lists every entry in this range, one per row, in this phone’s time zone. It opens in Excel, Numbers or Google Sheets.</p>
			</div>
		</main>
	)
}
