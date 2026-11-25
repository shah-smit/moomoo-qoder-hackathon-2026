#!/usr/bin/env node
import { App } from '@slack/bolt';
import { readFileSync, writeFileSync, existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const HERE = dirname(fileURLToPath(import.meta.url));
const API = (process.env.QODER_API_BASE_URL ?? 'https://api.qoder.com').replace(/\/$/, '');
const CHECK_ONLY = process.argv.includes('--check');

function need(name) {
  const value = process.env[name];
  if (!value) {
    console.error(`Missing ${name}. Copy .env.example to .env and fill it in.`);
    process.exit(1);
  }
  return value;
}

const PAT = need('QODER_PAT');
const IDENTITY_ID = need('QODER_IDENTITY_ID');
const TEMPLATE_ID = need('QODER_TEMPLATE_ID');

async function qoder(path, init = {}) {
  const res = await fetch(`${API}${path}`, {
    ...init,
    headers: {
      Authorization: `Bearer ${PAT}`,
      'Content-Type': 'application/json',
      ...(init.headers ?? {}),
    },
  });
  if (!res.ok) {
    const body = await res.text();
    throw Object.assign(new Error(`${res.status} ${body.slice(0, 300)}`), { status: res.status });
  }
  return res.json();
}

const REQUIRED_SCOPES = [
  'app_mentions:read',
  'chat:write',
  'im:history',
  'im:read',
  'im:write',
];

if (CHECK_ONLY) {
  const template = await qoder(`/api/v1/forward/templates/${TEMPLATE_ID}`);
  const t = template.item ?? template;
  console.log(`PAT ok — template "${t.name ?? t.id}" (${t.id ?? TEMPLATE_ID}), identity ${IDENTITY_ID}`);

  const res = await fetch('https://slack.com/api/auth.test', {
    headers: { Authorization: `Bearer ${need('SLACK_BOT_TOKEN')}` },
  });
  const auth = await res.json();
  if (!auth.ok) {
    console.error(`Slack bot token rejected: ${auth.error}`);
    process.exit(1);
  }

  const granted = (res.headers.get('x-oauth-scopes') ?? '')
    .split(',')
    .map((scope) => scope.trim())
    .filter(Boolean);
  const missing = REQUIRED_SCOPES.filter((scope) => !granted.includes(scope));

  console.log(`Slack ok — ${auth.team}.slack.com, bot @${auth.user}`);
  console.log(`  granted: ${granted.join(', ') || '(none)'}`);
  if (missing.length) {
    console.error(`  MISSING: ${missing.join(', ')} — Slack will not deliver your messages until these are added and the app is reinstalled.`);
    process.exit(2);
  }
  console.log('  all required scopes granted');
  process.exit(0);
}

const STATE_FILE = join(HERE, '.sessions.json');
const state = existsSync(STATE_FILE)
  ? JSON.parse(readFileSync(STATE_FILE, 'utf8'))
  : { threads: {}, seen: {} };

function save() {
  writeFileSync(STATE_FILE, JSON.stringify(state, null, 2));
}

async function ensureSession(channelId) {
  if (state.threads[channelId]) return state.threads[channelId];

  const session = await qoder('/api/v1/forward/sessions', {
    method: 'POST',
    headers: { 'Idempotency-Key': `slack-${channelId}` },
    body: JSON.stringify({
      identity_id: IDENTITY_ID,
      template_id: TEMPLATE_ID,
      title: `Slack ${channelId}`,
    }),
  });

  state.threads[channelId] = { sessionId: session.id, lastEventId: null };
  save();
  return state.threads[channelId];
}

async function runTurn(entry, text) {
  await qoder(`/api/v1/forward/sessions/${entry.sessionId}/events`, {
    method: 'POST',
    body: JSON.stringify({
      events: [{ type: 'user.message', content: [{ type: 'text', text }] }],
    }),
  });

  let reply = '';
  const deadline = Date.now() + 10 * 60_000;

  while (Date.now() < deadline) {
    const params = new URLSearchParams({
      order: 'asc',
      limit: '100',
      type: 'agent.message,session.status_idle,session.error',
    });
    if (entry.lastEventId) params.set('after_id', entry.lastEventId);

    const page = await qoder(`/api/v1/forward/sessions/${entry.sessionId}/events?${params}`);

    for (const event of page.data) {
      entry.lastEventId = event.id;

      if (event.type === 'agent.message') {
        reply += (event.content ?? [])
          .filter((block) => block.type === 'text')
          .map((block) => block.text)
          .join('');
      }
      if (event.type === 'session.status_idle') {
        save();
        return reply.trim();
      }
      if (event.type === 'session.error') {
        save();
        throw new Error(`agent error: ${JSON.stringify(event.error)}`);
      }
    }

    save();
    if (!page.has_more) await new Promise((resolve) => setTimeout(resolve, 1200));
  }

  throw new Error('timed out after 10 minutes');
}

function splitMessage(text, size = 3500) {
  const parts = [];
  for (let i = 0; i < text.length; i += size) parts.push(text.slice(i, i + size));
  return parts.length ? parts : ['(empty reply)'];
}

const app = new App({
  token: need('SLACK_BOT_TOKEN'),
  appToken: need('SLACK_APP_TOKEN'),
  socketMode: true,
});

function alreadySeen(eventId) {
  if (state.seen[eventId]) return true;
  state.seen[eventId] = Date.now();
  for (const id of Object.keys(state.seen)) {
    if (Date.now() - state.seen[id] > 3_600_000) delete state.seen[id];
  }
  save();
  return false;
}

async function handle({ event, client }) {
  if (alreadySeen(event.event_id)) return;

  const text = (event.text ?? '').replace(/<@[^>]+>/g, '').trim();
  if (!text) return;

  // One Forward session per Slack channel/DM; threads share it so context survives replies.
  const channelId = event.channel;
  const replyThread = event.thread_ts ?? (event.channel_type === 'im' ? undefined : event.ts);

  const placeholder = await client.chat.postMessage({
    channel: channelId,
    thread_ts: replyThread,
    text: ':hourglass_flowing_sand: thinking…',
  });

  try {
    if (text.toLowerCase() === 'new') {
      delete state.threads[channelId];
      save();
      await client.chat.update({
        channel: channelId,
        ts: placeholder.ts,
        text: 'Started a fresh session.',
      });
      return;
    }

    const entry = await ensureSession(channelId);
    const reply = await runTurn(entry, text);
    const [first, ...rest] = splitMessage(reply);

    await client.chat.update({ channel: channelId, ts: placeholder.ts, text: first });
    for (const part of rest) {
      await client.chat.postMessage({ channel: channelId, thread_ts: replyThread, text: part });
    }
  } catch (error) {
    await client.chat.update({
      channel: channelId,
      ts: placeholder.ts,
      text:
        error.status === 409
          ? 'Still working on the previous message — try again in a moment.'
          : `Something went wrong: ${error.message}`,
    });
  }
}

app.use(async ({ payload, next }) => {
  const kind = payload?.event?.type ?? payload?.type ?? 'unknown';
  console.log(`[in] ${kind}`);
  await next();
});

app.event('app_mention', handle);
app.event('message', async (args) => {
  const { event } = args;
  if (event.channel_type !== 'im' || event.bot_id || event.subtype) return;
  await handle(args);
});

await app.start();
console.log('Slack ⇄ Qoder adapter is running (Socket Mode).');
