import { spawn, spawnSync } from 'node:child_process'
import { mkdtemp, realpath, rm } from 'node:fs/promises'
import { delimiter, isAbsolute, join, relative, resolve } from 'node:path'
import { tmpdir } from 'node:os'
import { setTimeout as delay } from 'node:timers/promises'

const root = resolve(import.meta.dirname, '../..')
const frontend = resolve(root, 'frontend')
const python = process.env.PYTHON || (
  process.platform === 'win32'
    ? resolve(root, '.venv/Scripts/python.exe')
    : 'python'
)
const testDataRoot = await mkdtemp(join(tmpdir(), 'forgesight-e2e-'))
const testDbPath = join(testDataRoot, 'forgesight.sqlite3').replaceAll('\\', '/')
const env = {
  ...process.env,
  PYTHONPATH: [
    resolve(root, 'backend/src'),
    ...(process.platform === 'win32' ? [resolve(root, '.venv/Lib/site-packages')] : []),
    process.env.PYTHONPATH,
  ].filter(Boolean).join(delimiter),
  APP_API_KEY: 'playwright-local-test-key-0123456789abcdef',
  APP_ENV: 'development',
  APP_DEBUG: 'false',
  AUTH_MODE: 'local',
  AUTO_CREATE_SCHEMA: 'false',
  ALLOWED_ORIGINS: 'http://127.0.0.1:4173,http://localhost:5173',
  DATABASE_URL: `sqlite:///${testDbPath}`,
  DATABASE_URL_UNPOOLED: `sqlite:///${testDbPath}`,
  STORAGE_PATH: resolve(testDataRoot, 'media'),
  MODEL_PATH: resolve(testDataRoot, 'models/current.npz'),
}

const migrate = spawnSync(
  python,
  ['-m', 'alembic', '-c', 'backend/alembic.ini', 'upgrade', 'head'],
  { cwd: root, env, stdio: 'inherit', windowsHide: true },
)
if (migrate.status !== 0) {
  throw new Error(`Failed to apply Alembic migrations for E2E test DB (exit ${migrate.status})`)
}

const api = spawn(
  python,
  [
    '-m', 'uvicorn', 'forgesight.api:app', '--app-dir', 'backend/src',
    '--host', '127.0.0.1', '--port', '8000',
  ],
  { cwd: root, env, stdio: 'inherit', windowsHide: true },
)
const vite = spawn(
  process.execPath,
  [resolve(frontend, 'node_modules/vite/bin/vite.js'), '--host', '127.0.0.1', '--port', '4173', '--strictPort'],
  { cwd: frontend, env: process.env, stdio: 'inherit', windowsHide: true },
)
const children = [api, vite].map(child => ({ child, exited: false }))
for (const entry of children) entry.child.on('exit', () => { entry.exited = true })

function stop(entry) {
  if (entry.exited || !entry.child.pid) return
  entry.child.kill('SIGTERM')
}

async function waitFor(url, entry, name) {
  const deadline = Date.now() + 60_000
  while (Date.now() < deadline) {
    if (entry.exited) throw new Error(`The ${name} exited before becoming healthy.`)
    try {
      const response = await fetch(url)
      if (response.ok) return
    } catch { /* the test API is still starting */ }
    await delay(250)
  }
  throw new Error(`The ${name} did not become healthy within 60 seconds.`)
}

let testExitCode = 1
try {
  await waitFor('http://127.0.0.1:8000/api/v1/health', children[0], 'test API')
  await waitFor('http://127.0.0.1:4173/', children[1], 'Vite server')
  const cli = resolve(frontend, 'node_modules/@playwright/test/cli.js')
  const runner = spawn(process.execPath, [cli, 'test', ...process.argv.slice(2)], {
    cwd: frontend,
    env,
    stdio: 'inherit',
    windowsHide: true,
  })
  testExitCode = await new Promise((resolveExit, reject) => {
    runner.on('error', reject)
    runner.on('exit', code => resolveExit(code ?? 1))
  })
} catch (error) {
  process.stderr.write(`${error instanceof Error ? error.message : String(error)}\n`)
} finally {
  for (const entry of children) stop(entry)
  await Promise.all(children.map(async entry => {
    if (entry.exited) return
    await Promise.race([new Promise(resolveExit => entry.child.once('exit', resolveExit)), delay(5_000)])
    if (!entry.exited) entry.child.kill('SIGKILL')
  }))
  const tempRoot = await realpath(tmpdir())
  const testRoot = await realpath(testDataRoot)
  const relativeTestRoot = relative(tempRoot, testRoot)
  if (!relativeTestRoot || relativeTestRoot.startsWith('..') || isAbsolute(relativeTestRoot)) {
    throw new Error('Refusing to remove test data outside its dedicated temporary directory.')
  }
  await rm(testRoot, { recursive: true, force: true })
}

process.exitCode = testExitCode
