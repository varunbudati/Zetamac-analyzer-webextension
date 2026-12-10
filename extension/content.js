// content.js - Zetamac -> Obsidian (isolated world)
//
// Three jobs:
//  1. Timestamp every keystroke in the answer box so each question can be split
//     into think time (problem shown -> first digit) and type time (first digit
//     -> answer complete). Zetamac only reports total time per problem.
//  2. Read the game's real configuration out of the page (ranges + duration).
//     The duration is NOT in the URL, so the old `?s=` lookup always fell back
//     to 120 and mislabelled 30/60/300/600-second runs.
//  3. Turn the intercepted problem log into an Obsidian note and save it.

(function () {
  'use strict';

  // Obsidian link appended to every note. Change it to your own note, or set it to '' to omit.
  const NOTE_BACKLINK = '[[Quant Prep]]';

  // ── 1. Keystroke capture ────────────────────────────────────────────────
  // Capture phase on document, so we see the value before Zetamac's own input
  // handler consumes it and swaps in the next problem.

  const keyStream = [];

  document.addEventListener(
    'input',
    function (e) {
      const t = e.target;
      if (t && t.classList && t.classList.contains('answer')) {
        keyStream.push({ t: performance.now(), v: String(t.value) });
      }
    },
    true
  );

  // ── 2. Game configuration ───────────────────────────────────────────────

  function readGameConfig() {
    const cfg = {
      key: (window.location.search.match(/key=([0-9a-f]+)/) || [])[1] || '',
      options: null,
      duration: 120,
    };
    // The page bootstraps with: init({"add":true,...,"duration":300,...})
    const scripts = document.querySelectorAll('script[type="module"]');
    for (const s of scripts) {
      const m = (s.textContent || '').match(/init\(\s*(\{[\s\S]*?\})\s*\)/);
      if (m) {
        try {
          cfg.options = JSON.parse(m[1]);
        } catch (err) {
          console.warn('[Zetamac→Obsidian] Could not parse game options:', err);
        }
        break;
      }
    }
    if (cfg.options && cfg.options.duration) cfg.duration = cfg.options.duration;
    return cfg;
  }

  function describeMode(o, duration) {
    if (!o) return duration + 's';
    const parts = [];
    if (o.add) parts.push('+ ' + o.add_left_min + '-' + o.add_left_max + ' & ' + o.add_right_min + '-' + o.add_right_max);
    if (o.sub) parts.push('−');
    if (o.mul) parts.push('× ' + o.mul_left_min + '-' + o.mul_left_max + ' & ' + o.mul_right_min + '-' + o.mul_right_max);
    if (o.div) parts.push('÷');
    return parts.join(' · ') + ' · ' + duration + 's';
  }

  // ── 3. Align keystrokes to problems ─────────────────────────────────────
  // Zetamac advances the instant the typed value equals the answer, so a value
  // matching the answer is exactly a problem boundary. If anything fails to
  // line up (e.g. this script loaded a beat late) we drop the timing data
  // rather than report numbers that are quietly off by one problem.

  function alignKeystrokes(problemLog, stream) {
    const groups = problemLog.map(() => []);
    let i = 0;
    for (const ev of stream) {
      if (i >= problemLog.length) break;
      groups[i].push(ev);
      if (ev.v.trim() === String(problemLog[i].answer)) i++;
    }
    for (let k = 0; k < problemLog.length; k++) {
      if (problemLog[k].timeMs <= 0) continue; // unsolved final problem
      const g = groups[k];
      if (!g.length || g[g.length - 1].v.trim() !== String(problemLog[k].answer)) {
        return null; // misaligned - better no data than wrong data
      }
    }
    return groups;
  }

  function enrich(problemLog) {
    const groups = alignKeystrokes(problemLog, keyStream);
    return problemLog.map((p, i) => {
      const out = {
        problem: p.problem,
        answer: p.answer,
        timeMs: p.timeMs,
        operation: classifyOperation(p.problem),
        thinkMs: null,
        typeMs: null,
        keys: null,
        fixes: 0,
      };
      const g = groups && groups[i];
      if (g && g.length) {
        const typeMs = g[g.length - 1].t - g[0].t;
        out.typeMs = Math.max(0, Math.round(typeMs));
        if (p.timeMs > 0) out.thinkMs = Math.max(0, Math.round(p.timeMs - typeMs));
        out.keys = g.length;
        out.fixes = Math.max(0, g.length - String(p.answer).length);
      }
      return out;
    });
  }

  // ── 4. Game end ─────────────────────────────────────────────────────────

  window.addEventListener('message', async function (e) {
    if (!e.data || e.data.source !== 'zetamac-obsidian-interceptor' || e.data.type !== 'GAME_END') {
      return;
    }

    const config = readGameConfig();
    const problems = enrich(e.data.problemLog);
    const keystrokeCount = keyStream.length;
    // Start the next game with a clean stream so back-to-back games keep their timing.
    keyStream.length = 0;
    console.log('[Zetamac→Obsidian] Game ended.', problems.length, 'problems,', keystrokeCount, 'keystrokes');

    let settings;
    try {
      settings = await new Promise((resolve, reject) => {
        chrome.runtime.sendMessage({ type: 'GET_SETTINGS' }, (resp) => {
          if (chrome.runtime.lastError) reject(chrome.runtime.lastError);
          else resolve(resp || { subfolder: 'Zetamac', autoDownload: true, vaultPath: '' });
        });
      });
    } catch (err) {
      console.error('[Zetamac→Obsidian] Failed to get settings:', err);
      settings = { subfolder: 'Zetamac', autoDownload: true, vaultPath: '' };
    }

    const stats = summarise(problems, config);

    // Accidental start: the page was opened and the clock ran out with nobody
    // playing. Detected by rate, not raw score, so a genuinely bad short run is
    // never discarded — real runs sit around 2-4s per answer.
    if (settings.skipAbandoned !== false && isAbandoned(stats)) {
      console.log('[Zetamac→Obsidian] Abandoned run (' + stats.score + ' solved) — not exported.');
      showNotification(
        stats.score === 0
          ? 'Nothing solved — run not logged'
          : 'Looks like an abandoned run — not logged',
        'warning',
        3000
      );
      return;
    }

    const markdown = generateMarkdown(problems, stats, config);
    const now = new Date();
    const filename = 'Zetamac ' + formatDate(now) + ' ' + formatTime(now) + '.md';

    // Stash a compact summary so the popup can show it without opening Obsidian.
    try {
      chrome.storage.local.set({
        lastSession: {
          when: now.toISOString(),
          score: stats.score,
          medianMs: stats.medianMs,
          avgMs: stats.avgMs,
          thinkMs: stats.thinkAvgMs,
          typeMs: stats.typeAvgMs,
          stalls: stats.stalls,
          slowest: stats.slowest.slice(0, 3).map((p) => ({
            problem: prettifyProblem(p.problem),
            ms: p.timeMs,
          })),
        },
      });
    } catch (err) {
      /* storage is a nicety, never block the export on it */
    }

    if (settings.autoDownload !== false) {
      chrome.runtime.sendMessage(
        {
          type: 'DOWNLOAD_MD',
          filename: filename,
          content: markdown,
          subfolder: settings.subfolder || '',
          vaultPath: settings.vaultPath || '',
        },
        (response) => {
          if (chrome.runtime.lastError) {
            console.error('[Zetamac→Obsidian] Download message failed:', chrome.runtime.lastError);
            showNotification('Export failed — check extension settings', 'error');
          } else if (response && response.success) {
            showResult(stats);
          } else {
            console.error('[Zetamac→Obsidian] Download response error:', response);
            showNotification('Export may have failed — check downloads', 'warning');
          }
        }
      );
    } else {
      try {
        await navigator.clipboard.writeText(markdown);
        showNotification('Copied to clipboard', 'success');
      } catch {
        console.log('[Zetamac→Obsidian] Markdown:\n', markdown);
        showNotification('Check console for markdown output', 'warning');
      }
    }
  });

  // ── Statistics ──────────────────────────────────────────────────────────

  const OPS = ['addition', 'subtraction', 'multiplication', 'division'];
  const OP_SYMBOLS = { addition: '➕', subtraction: '➖', multiplication: '✖️', division: '➗' };

  // Kept in sync with is_abandoned() in zetamac_core.py.
  const ABANDONED_MAX_SCORE = 10;
  const ABANDONED_MIN_AVG_MS = 10000;

  function isAbandoned(s) {
    if (s.score <= 0) return true;
    return s.score < ABANDONED_MAX_SCORE && s.avgMs > ABANDONED_MIN_AVG_MS;
  }

  function median(values) {
    const v = values.slice().sort((a, b) => a - b);
    if (!v.length) return 0;
    const m = v.length >> 1;
    return v.length % 2 ? v[m] : (v[m - 1] + v[m]) / 2;
  }

  const avg = (v) => (v.length ? v.reduce((a, b) => a + b, 0) / v.length : 0);

  function summarise(problems, config) {
    const solved = problems.filter((p) => p.timeMs > 0);
    const unsolved = problems.filter((p) => p.timeMs <= 0);
    const times = solved.map((p) => p.timeMs);
    const med = median(times);

    const ops = {};
    for (const op of OPS) {
      const items = solved.filter((p) => p.operation === op);
      if (!items.length) continue;
      const t = items.map((p) => p.timeMs);
      ops[op] = {
        count: items.length,
        avgMs: avg(t),
        medianMs: median(t),
        fastest: Math.min(...t),
        slowest: Math.max(...t),
      };
    }

    const think = solved.map((p) => p.thinkMs).filter((x) => x !== null);
    const typing = solved.map((p) => p.typeMs).filter((x) => x !== null);

    // 30-second blocks, from the running total of solve times.
    const splits = [];
    const blockCount = Math.max(1, Math.round(config.duration / 30));
    let cum = 0;
    const stamped = solved.map((p) => ({ p, at: (cum += p.timeMs) / 1000 }));
    for (let i = 0; i < blockCount; i++) {
      const inBlock = stamped.filter((x) => x.at >= i * 30 && x.at < (i + 1) * 30);
      splits.push({
        label: i * 30 + '-' + (i + 1) * 30 + 's',
        count: inBlock.length,
        avgMs: avg(inBlock.map((x) => x.p.timeMs)),
      });
    }

    return {
      score: solved.length,
      solved,
      unsolved,
      ops,
      splits,
      avgMs: avg(times),
      medianMs: med,
      fastestMs: times.length ? Math.min(...times) : 0,
      slowestMs: times.length ? Math.max(...times) : 0,
      stalls: solved.filter((p) => p.timeMs >= med * 2).length,
      slowest: solved.slice().sort((a, b) => b.timeMs - a.timeMs).slice(0, 5),
      hasTiming: think.length > 0,
      thinkAvgMs: think.length ? avg(think) : null,
      typeAvgMs: typing.length ? avg(typing) : null,
      keystrokes: solved.reduce((a, p) => a + (p.keys || 0), 0),
      fixes: solved.reduce((a, p) => a + (p.fixes || 0), 0),
      deadMs: Math.max(0, config.duration * 1000 - times.reduce((a, b) => a + b, 0)),
    };
  }

  // ── Markdown ────────────────────────────────────────────────────────────

  function generateMarkdown(problems, s, config) {
    const now = new Date();
    const L = [];

    L.push('---');
    L.push('tags: [zetamac, mental-math]');
    L.push('date: ' + formatDate(now));
    L.push('time: "' + formatTime(now).replace('-', ':') + '"');
    L.push('score: ' + s.score);
    L.push('duration: ' + config.duration);
    L.push('avg_time_ms: ' + Math.round(s.avgMs));
    L.push('median_time_ms: ' + Math.round(s.medianMs));
    L.push('fastest_ms: ' + Math.round(s.fastestMs));
    L.push('slowest_ms: ' + Math.round(s.slowestMs));
    L.push('stalls: ' + s.stalls);
    if (s.hasTiming) {
      L.push('think_avg_ms: ' + Math.round(s.thinkAvgMs));
      L.push('type_avg_ms: ' + Math.round(s.typeAvgMs));
      L.push('keystrokes: ' + s.keystrokes);
      L.push('fixes: ' + s.fixes);
    }
    if (config.key) L.push('config_key: ' + config.key);
    L.push('mode: "' + describeMode(config.options, config.duration) + '"');
    for (const op of OPS) {
      if (!s.ops[op]) continue;
      L.push(op + '_count: ' + s.ops[op].count);
      L.push(op + '_avg_ms: ' + Math.round(s.ops[op].avgMs));
    }
    L.push('---');
    L.push('');
    L.push('# Zetamac Session — ' + formatPrettyDate(now));
    L.push('');
    L.push('> [!abstract] ' + s.score + ' solved in ' + config.duration + 's · median ' +
      ms(s.medianMs) + ' · fastest ' + ms(s.fastestMs) + ' · slowest ' + ms(s.slowestMs));
    L.push('');
    L.push('`' + sparkline(s.solved.map((p) => p.timeMs)) + '`');
    L.push('*Time per question, in order. Taller means slower.*');
    L.push('');

    // Summary
    L.push('## 📊 Summary');
    L.push('');
    L.push('| Operation | Solved | Median | Avg | Fastest | Slowest |');
    L.push('|-----------|--------|--------|-----|---------|---------|');
    for (const op of OPS) {
      if (!s.ops[op]) continue;
      const o = s.ops[op];
      L.push('| ' + OP_SYMBOLS[op] + ' ' + capitalize(op) + ' | ' + o.count + ' | ' +
        ms(o.medianMs) + ' | ' + ms(o.avgMs) + ' | ' + ms(o.fastest) + ' | ' + ms(o.slowest) + ' |');
    }
    L.push('| **Total** | **' + s.score + '** | **' + ms(s.medianMs) + '** | **' + ms(s.avgMs) + '** | ' +
      ms(s.fastestMs) + ' | ' + ms(s.slowestMs) + ' |');
    L.push('');

    // Pace
    L.push('## ⏱️ Pace Across the Clock');
    L.push('');
    L.push('| Block | Solved | Avg time | |');
    L.push('|-------|--------|----------|---|');
    for (const b of s.splits) {
      L.push('| ' + b.label + ' | ' + b.count + ' | ' + (b.count ? ms(b.avgMs) : '—') +
        ' | ' + '█'.repeat(b.count) + ' |');
    }
    L.push('');

    // Slowest
    if (s.slowest.length) {
      L.push('## 🐌 Slowest Problems');
      L.push('');
      L.push('| # | Problem | Time | Answer | Operation |');
      L.push('|---|---------|------|--------|-----------|');
      s.slowest.forEach((p, i) => {
        L.push('| ' + (i + 1) + ' | ' + prettifyProblem(p.problem) + ' | ' + ms(p.timeMs) + ' | ' +
          p.answer + ' | ' + (OP_SYMBOLS[p.operation] || '?') + ' |');
      });
      L.push('');
    }

    if (s.unsolved.length) {
      L.push('## ⌛ Unsolved (Timer Expired)');
      L.push('');
      s.unsolved.forEach((p) => {
        L.push('- **' + prettifyProblem(p.problem) + '** = ' + p.answer);
      });
      L.push('');
    }

    // Full log
    L.push('## 📋 Full Log');
    L.push('');
    if (s.hasTiming) {
      L.push('*Think = problem shown until your first keystroke. Type = first keystroke until the answer was complete.*');
      L.push('');
      L.push('| # | Problem | Answer | Time | Think | Type | Keys | Fixes |');
      L.push('|---|---------|--------|------|-------|------|------|-------|');
      s.solved.forEach((p, i) => {
        L.push('| ' + (i + 1) + ' | ' + prettifyProblem(p.problem) + ' | ' + p.answer + ' | ' +
          ms(p.timeMs) + ' | ' + (p.thinkMs === null ? '—' : ms(p.thinkMs)) + ' | ' +
          (p.typeMs === null ? '—' : ms(p.typeMs)) + ' | ' + (p.keys === null ? '—' : p.keys) +
          ' | ' + (p.fixes || '') + ' |');
      });
    } else {
      L.push('| # | Problem | Answer | Time |');
      L.push('|---|---------|--------|------|');
      s.solved.forEach((p, i) => {
        L.push('| ' + (i + 1) + ' | ' + prettifyProblem(p.problem) + ' | ' + p.answer + ' | ' + ms(p.timeMs) + ' |');
      });
    }
    L.push('');

    // Advice
    L.push('## 💡 Areas to Improve');
    L.push('');
    for (const line of advice(s, config)) L.push('- ' + line);
    L.push('');
    L.push('---');
    L.push('');
    L.push('Run `python analyze.py --last` or open the dashboard for the full breakdown against your history.');
    L.push('');
    if (NOTE_BACKLINK) L.push(NOTE_BACKLINK);
    L.push('');
    return L.join('\n');
  }

  function advice(s, config) {
    const out = [];
    const opEntries = Object.entries(s.ops);

    if (opEntries.length > 1) {
      const slowest = opEntries.slice().sort((a, b) => b[1].medianMs - a[1].medianMs)[0];
      const fastest = opEntries.slice().sort((a, b) => a[1].medianMs - b[1].medianMs)[0];
      out.push('**' + capitalize(slowest[0]) + '** was your slowest operation (median ' + ms(slowest[1].medianMs) +
        ') and **' + capitalize(fastest[0]) + '** your fastest (' + ms(fastest[1].medianMs) + ').');
    }

    if (s.stalls) {
      const stallMs = s.solved.filter((p) => p.timeMs >= s.medianMs * 2)
        .reduce((a, p) => a + (p.timeMs - s.medianMs), 0);
      out.push('**' + s.stalls + (s.stalls === 1 ? ' stall**' : ' stalls**') + ' (over ' + ms(s.medianMs * 2) + ') cost about ' +
        (stallMs / 1000).toFixed(1) + 's — roughly ' + (stallMs / s.medianMs).toFixed(1) +
        ' more questions. Stalls, not your top speed, are what is capping this score.');
    }

    const factors = {};
    for (const p of s.slowest) {
      const parts = p.problem.split(/[*/]/).map((x) => x.trim());
      if (p.operation === 'multiplication' && parts.length === 2) {
        factors['×' + parts[0]] = true;
      } else if (p.operation === 'division' && parts.length === 2) {
        factors['÷' + parts[1]] = true;
      }
    }
    const keys = Object.keys(factors);
    if (keys.length) out.push('Slowest answers involved: ' + keys.join(', ') + '.');

    const active = s.splits.filter((b) => b.count);
    if (active.length >= 2) {
      const first = active[0], last = active[active.length - 1];
      if (last.avgMs > first.avgMs * 1.15) {
        out.push('You faded: ' + ms(first.avgMs) + ' average in ' + first.label + ' versus ' +
          ms(last.avgMs) + ' in ' + last.label + '.');
      } else if (first.avgMs > last.avgMs * 1.15) {
        out.push('You started cold: ' + ms(first.avgMs) + ' in ' + first.label + ' versus ' +
          ms(last.avgMs) + ' in ' + last.label + '. Warm up before the run that counts.');
      }
    }

    if (s.hasTiming) {
      const share = s.typeAvgMs / (s.thinkAvgMs + s.typeAvgMs);
      out.push('Average ' + ms(s.thinkAvgMs) + ' thinking and ' + ms(s.typeAvgMs) + ' typing — ' +
        Math.round(share * 100) + '% of each answer was keyboard time.');
      if (s.fixes >= 4) {
        out.push('**' + s.fixes + ' wasted keystrokes** from corrections. Slow down by a hair on entry; ' +
          'a backspace costs more than the digit saved.');
      }
    }

    if (s.deadMs > 6000) {
      out.push((s.deadMs / 1000).toFixed(1) + 's of the clock is unaccounted for — the final unsolved ' +
        'problem plus any freeze.');
    }

    return out;
  }

  // ── Utilities ───────────────────────────────────────────────────────────

  function classifyOperation(plain) {
    if (plain.includes('+')) return 'addition';
    if (plain.includes('*')) return 'multiplication';
    if (plain.includes('/')) return 'division';
    if (plain.includes('-')) return 'subtraction';
    return 'unknown';
  }

  function prettifyProblem(plain) {
    return plain.replace(/\*/g, '×').replace(/\//g, '÷').replace(/-/g, '−');
  }

  function ms(v) {
    return (v / 1000).toFixed(2) + 's';
  }

  function sparkline(values) {
    if (!values.length) return '';
    const blocks = '▁▂▃▄▅▆▇█';
    const lo = Math.min(...values);
    const hi = Math.max(...values);
    const span = hi - lo || 1;
    return values.map((v) => blocks[Math.min(7, Math.floor((v - lo) / span * 7.99))]).join('');
  }

  const capitalize = (s) => s.charAt(0).toUpperCase() + s.slice(1);

  function formatDate(d) {
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' +
      String(d.getDate()).padStart(2, '0');
  }

  function formatTime(d) {
    return String(d.getHours()).padStart(2, '0') + '-' + String(d.getMinutes()).padStart(2, '0');
  }

  function formatPrettyDate(d) {
    const months = ['January', 'February', 'March', 'April', 'May', 'June', 'July',
      'August', 'September', 'October', 'November', 'December'];
    return months[d.getMonth()] + ' ' + d.getDate() + ', ' + d.getFullYear();
  }

  // ── Toast ───────────────────────────────────────────────────────────────

  function showResult(s) {
    const lines = [
      '<b style="font-size:19px">' + s.score + ' solved</b>',
      'median ' + ms(s.medianMs) + '  ·  fastest ' + ms(s.fastestMs),
    ];
    if (s.hasTiming) {
      lines.push('think ' + ms(s.thinkAvgMs) + '  ·  type ' + ms(s.typeAvgMs));
    }
    if (s.stalls) lines.push(s.stalls + ' stall' + (s.stalls > 1 ? 's' : '') + ' over ' + ms(s.medianMs * 2));
    lines.push('<span style="opacity:.7">Saved to your vault</span>');
    showNotification(lines.join('<br>'), 'success', 7000);
  }

  function showNotification(message, type = 'success', ttl = 4000) {
    const existing = document.getElementById('zetamac-obsidian-toast');
    if (existing) existing.remove();

    const toast = document.createElement('div');
    toast.id = 'zetamac-obsidian-toast';
    toast.innerHTML = message;
    Object.assign(toast.style, {
      position: 'fixed',
      bottom: '24px',
      right: '24px',
      padding: '16px 22px',
      borderRadius: '14px',
      color: '#fff',
      fontSize: '13.5px',
      lineHeight: '1.65',
      fontFamily: "'Inter', 'Segoe UI', system-ui, sans-serif",
      fontWeight: '500',
      zIndex: '999999',
      boxShadow: '0 12px 40px rgba(0,0,0,.35)',
      transition: 'all .4s cubic-bezier(.16,1,.3,1)',
      transform: 'translateY(20px)',
      opacity: '0',
      background: type === 'success'
        ? 'linear-gradient(135deg,#7c3aed,#a855f7)'
        : 'linear-gradient(135deg,#f59e0b,#ef4444)',
    });

    document.body.appendChild(toast);
    requestAnimationFrame(() => {
      toast.style.transform = 'translateY(0)';
      toast.style.opacity = '1';
    });
    setTimeout(() => {
      toast.style.transform = 'translateY(20px)';
      toast.style.opacity = '0';
      setTimeout(() => toast.remove(), 400);
    }, ttl);
  }

  console.log('[Zetamac→Obsidian] Content script ready, timing keystrokes.');
})();
