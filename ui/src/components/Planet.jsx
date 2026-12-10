// A small planet with a rose under a glass dome, a volcano and a sky of stars.
// Drawn for this app (not traced from the book), in its spirit.

function Sparkle({ x, y, r, className }) {
	const k = r * 0.28
	return (
		<path
			className={className}
			d={`M${x} ${y - r} Q${x + k} ${y - k} ${x + r} ${y} Q${x + k} ${y + k} ${x} ${y + r} Q${x - k} ${y + k} ${x - r} ${y} Q${x - k} ${y - k} ${x} ${y - r}Z`}
		/>
	)
}

const STARS = [
	[28, 30, 5, 'twinkle a'],
	[86, 64, 3, ''],
	[132, 22, 4, 'twinkle b'],
	[188, 50, 2.5, ''],
	[322, 26, 6, 'twinkle c'],
	[300, 74, 2.5, ''],
	[54, 108, 2.5, ''],
	[150, 118, 3.5, 'twinkle b'],
	[236, 18, 2.5, ''],
]

export default function Planet({ className = '' }) {
	return (
		<svg className={`planet ${className}`} viewBox="0 0 360 160" role="img" aria-label="A small planet with a rose under a glass dome">
			<defs>
				<radialGradient id="sand" cx="40%" cy="20%" r="80%">
					<stop offset="0" stopColor="var(--sand-hi)" />
					<stop offset="1" stopColor="var(--sand-lo)" />
				</radialGradient>
				<clipPath id="planet-clip">
					<circle cx="252" cy="236" r="112" />
				</clipPath>
			</defs>

			<g className="stars">
				{STARS.map(([x, y, r, c]) => (
					<Sparkle key={`${x}-${y}`} x={x} y={y} r={r} className={c} />
				))}
			</g>

			<circle cx="252" cy="236" r="112" fill="url(#sand)" />
			<g clipPath="url(#planet-clip)" className="craters">
				<ellipse cx="214" cy="150" rx="9" ry="3.5" />
				<ellipse cx="292" cy="146" rx="6" ry="2.5" />
				<ellipse cx="250" cy="160" rx="4" ry="1.6" />
			</g>

			{/* a little volcano, swept clean */}
			<path className="volcano" d="M180 148 L185 136 L191 136 L196 148 Z" transform="rotate(-35 188 144)" />

			{/* the rose */}
			<path className="stem" d="M252 124 C251 114 253 106 252 97" />
			<path className="leaf" d="M252 112 C259 108 264 110 266 106 C259 104 255 106 252 112Z" />
			<path className="leaf" d="M252 117 C245 114 241 116 238 112 C245 110 249 112 252 117Z" />
			<path className="leaf" d="M248.5 97.5 L252 94 L255.5 97.5 L252 99Z" />
			<path className="petal back" d="M243.5 93 C241.5 83 245 79.5 249 81.5 C250.5 78 254 78 255.5 81.5 C259.5 79.5 262.5 83 260.5 93Z" />
			<path className="petal bud" d="M247.5 91 C247 85.5 250.5 83.5 252 83.5 C253.5 83.5 257 85.5 256.5 91Z" />
			<path className="petal spiral" d="M249.5 88 C249.5 84.5 254.5 84.5 254.5 87.5 C254.5 89.5 251.5 89.5 251.5 87.8" />
			<path className="petal" d="M243.5 89.5 C243.5 96.5 247.5 98.5 252 98.5 C256.5 98.5 260.5 96.5 260.5 89.5 C256 92.5 248 92.5 243.5 89.5Z" />
			<path className="petal fold" d="M243.5 89.5 C245 85.5 248.5 85 250.5 87.5 C248 89.5 246 91 243.5 89.5Z" />
			<path className="petal fold" d="M260.5 89.5 C259 85.5 255.5 85 253.5 87.5 C256 89.5 258 91 260.5 89.5Z" />

			{/* the glass dome */}
			<path className="dome" d="M231 125 C227 60 277 60 273 125" />
			<circle className="dome-knob" cx="252" cy="75" r="2.4" />
			<path className="dome-shine" d="M238 116 C235 100 239 88 245 83" />
		</svg>
	)
}
