import { useEffect, useRef, useState } from 'react'

const width = 384, height = 176, halfPaddle = 18
type Round = 'ready' | 'playing' | 'paused' | 'over'

function serve(direction: number) {
  return { x: width / 2, y: height / 2, vx: 124 * direction, vy: 35 * direction }
}

function newGame() {
  return { left: 104, right: 69, ball: serve(-1), scores: [0, 0] }
}

function keepOnCourt(y: number) {
  return Math.max(halfPaddle + 3, Math.min(height - halfPaddle - 3, y))
}

export function PaddlePreview() {
  const canvas = useRef<HTMLCanvasElement>(null)
  const game = useRef(newGame())
  const keys = useRef(new Set<string>())
  const [round, setRound] = useState<Round>('ready')
  const [score, setScore] = useState([0, 0])

  useEffect(() => {
    const pen = canvas.current?.getContext('2d')
    if (!pen) return
    const state = game.current
    function draw() {
      if (!pen) return
      pen.clearRect(0, 0, width, height)
      pen.fillStyle = '#8dddc6'
      pen.fillRect(12, Math.round(state.left) - halfPaddle, 5, halfPaddle * 2)
      pen.fillStyle = '#ffa065'
      pen.fillRect(width - 17, Math.round(state.right) - halfPaddle, 5, halfPaddle * 2)
      const ball = state.ball
      pen.fillStyle = '#fbe6ae'
      pen.fillRect(Math.round(ball.x) - 3, Math.round(ball.y) - 3, 6, 6)
    }
    draw()
    if (round !== 'playing') return
    let frame = 0, lastTime = performance.now()
    function tick(time: number) {
      const dt = Math.min((time - lastTime) / 1000, 0.035)
      lastTime = time
      const axis = Number(keys.current.has('ArrowDown')) - Number(keys.current.has('ArrowUp'))
      state.left = keepOnCourt(state.left + axis * 195 * dt)
      const ball = state.ball
      const target = ball.vx > 0 ? ball.y : height / 2
      state.right = keepOnCourt(state.right + Math.max(-74 * dt, Math.min(74 * dt, target - state.right)))
      ball.x += ball.vx * dt
      ball.y += ball.vy * dt
      if (ball.y < 3 || ball.y > height - 3) {
        ball.y = Math.max(3, Math.min(height - 3, ball.y))
        ball.vy *= -1
      }
      const leftward = ball.vx < 0
      const paddle = leftward ? state.left : state.right
      if ((leftward ? ball.x >= 12 && ball.x <= 20 : ball.x <= width - 12 && ball.x >= width - 20)
          && Math.abs(ball.y - paddle) <= halfPaddle + 3) {
        ball.vx = (leftward ? 1 : -1) * Math.min(216, Math.abs(ball.vx) + 12)
        ball.vy = (ball.y - paddle) * 5
      }
      if (ball.x < 0 || ball.x > width) {
        const winner = ball.x < 0 ? 1 : 0
        state.scores[winner] += 1
        setScore([...state.scores])
        state.ball = serve(winner === 0 ? 1 : -1)
        if (state.scores[winner] === 3) {
          draw()
          setRound('over')
          return
        }
      }
      draw()
      frame = requestAnimationFrame(tick)
    }
    function pause() { keys.current.clear(); setRound('paused') }
    function visibility() { if (document.hidden) pause() }
    frame = requestAnimationFrame(tick)
    window.addEventListener('blur', pause)
    document.addEventListener('visibilitychange', visibility)
    return () => {
      cancelAnimationFrame(frame)
      window.removeEventListener('blur', pause)
      document.removeEventListener('visibilitychange', visibility)
    }
  }, [round])

  function start() {
    if (round === 'ready' || round === 'over') {
      game.current = newGame()
      setScore([0, 0])
    }
    setRound('playing')
    canvas.current?.focus({ preventScroll: true })
  }
  function move(clientY: number) {
    const bounds = canvas.current?.getBoundingClientRect()
    if (bounds && round === 'playing') game.current.left = keepOnCourt((clientY - bounds.top) * height / bounds.height)
  }

  return <figure className="rally">
    <div className="rally__marquee"><span>PADDLE RALLY</span><output aria-label="Paddle Rally score" aria-live="polite">You {score[0]} <span> / </span> CPU {score[1]}</output></div>
    <div className="rally__screen">
      <canvas ref={canvas} width={width} height={height} tabIndex={round === 'playing' ? 0 : -1}
        aria-label="Paddle Rally court. Use the up and down arrow keys or drag the left paddle."
        onPointerDown={e => { if (round === 'playing') { e.currentTarget.setPointerCapture(e.pointerId); move(e.clientY) } }}
        onPointerMove={e => { if (e.pointerType === 'mouse' || e.buttons) move(e.clientY) }}
        onKeyDown={e => { if (['ArrowUp', 'ArrowDown'].includes(e.key)) { e.preventDefault(); keys.current.add(e.key) } }}
        onKeyUp={e => keys.current.delete(e.key)} onBlur={() => keys.current.clear()} />
      {round !== 'playing' && <div className="rally__overlay">
        {round === 'over' && <strong>{score[0] === 3 ? 'You won!' : 'CPU won'}</strong>}
        <button type="button" onClick={start}>
          {round === 'ready' ? 'Play a round' : round === 'paused' ? 'Resume' : 'Play again'} <span aria-hidden="true">▶</span>
        </button>
      </div>}
    </div>
    <figcaption><span>Drag or use ↑ ↓ · First to 3</span>{round === 'playing' && <button type="button" onClick={() => setRound('paused')}>Pause</button>}</figcaption>
  </figure>
}
