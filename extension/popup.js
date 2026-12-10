// popup.js — Zetamac → Obsidian settings popup

document.addEventListener('DOMContentLoaded', () => {
  const vaultPathInput = document.getElementById('vaultPath');
  const subfolderInput = document.getElementById('subfolder');
  const autoDownloadToggle = document.getElementById('autoDownload');
  const skipAbandonedToggle = document.getElementById('skipAbandoned');
  const saveBtn = document.getElementById('save');
  const methodIndicator = document.getElementById('methodIndicator');

  // Last run summary — populated by content.js when a game finishes
  chrome.storage.local.get({ lastSession: null }, (items) => {
    const s = items.lastSession;
    if (!s) return;
    const ms = (v) => (v == null ? '—' : (v / 1000).toFixed(2) + 's');
    document.getElementById('lrScore').textContent = s.score;
    document.getElementById('lrMedian').textContent = ms(s.medianMs);
    document.getElementById('lrThink').textContent = ms(s.thinkMs);
    document.getElementById('lrType').textContent = ms(s.typeMs);
    document.getElementById('lrWhen').textContent = relativeTime(new Date(s.when));
    if (s.slowest && s.slowest.length) {
      const slow = document.getElementById('lrSlow');
      slow.textContent = 'Slowest: ';
      s.slowest.forEach((p, i) => {
        if (i > 0) slow.appendChild(document.createTextNode(' · '));
        const b = document.createElement('b');
        b.textContent = p.problem;
        slow.appendChild(b);
        slow.appendChild(document.createTextNode(' ' + (p.ms / 1000).toFixed(1) + 's'));
      });
    }
    document.getElementById('lastRun').hidden = false;
  });

  function relativeTime(then) {
    const mins = Math.round((Date.now() - then.getTime()) / 60000);
    if (mins < 1) return 'just now';
    if (mins < 60) return mins + 'm ago';
    const hrs = Math.round(mins / 60);
    if (hrs < 24) return hrs + 'h ago';
    return Math.round(hrs / 24) + 'd ago';
  }

  // Load saved settings
  chrome.storage.sync.get(
    { vaultPath: '', subfolder: 'Zetamac', autoDownload: true, skipAbandoned: true },
    (items) => {
      vaultPathInput.value = items.vaultPath || '';
      subfolderInput.value = items.subfolder || '';
      autoDownloadToggle.checked = items.autoDownload !== false;
      skipAbandonedToggle.checked = items.skipAbandoned !== false;
      updateMethodIndicator(items.vaultPath);
    }
  );

  // Save settings
  saveBtn.addEventListener('click', () => {
    const settings = {
      vaultPath: vaultPathInput.value.trim(),
      subfolder: subfolderInput.value.trim(),
      autoDownload: autoDownloadToggle.checked,
      skipAbandoned: skipAbandonedToggle.checked,
    };

    chrome.storage.sync.set(settings, () => {
      if (chrome.runtime.lastError) {
        saveBtn.textContent = '❌ Error';
        console.error(chrome.runtime.lastError);
      } else {
        saveBtn.textContent = '✓ Saved!';
        saveBtn.classList.add('saved');
        updateMethodIndicator(settings.vaultPath);

        setTimeout(() => {
          saveBtn.textContent = 'Save Settings';
          saveBtn.classList.remove('saved');
        }, 1500);
      }
    });
  });

  // Allow Enter key to save
  vaultPathInput.addEventListener('keydown', handleEnter);
  subfolderInput.addEventListener('keydown', handleEnter);

  function handleEnter(e) {
    if (e.key === 'Enter') saveBtn.click();
  }

  // Test Connection logic
  const testBtn = document.getElementById('test');
  testBtn.addEventListener('click', () => {
    testBtn.textContent = 'Testing...';
    testBtn.className = 'btn btn-secondary testing';

    const vaultPath = vaultPathInput.value.trim();
    const subfolder = subfolderInput.value.trim();

    chrome.runtime.sendMessage(
      {
        type: 'DOWNLOAD_MD',
        filename: 'Zetamac Test Connection.md',
        content: '# Zetamac Connection Test\n\nYour Zetamac → Obsidian extension is working correctly!\n\n- Path: ' + (vaultPath || 'Downloads/' + subfolder) + '\n- Time: ' + new Date().toLocaleString() + '\n',
        subfolder: subfolder,
        vaultPath: vaultPath,
      },
      (response) => {
        if (chrome.runtime.lastError) {
          testBtn.textContent = '❌ Fail: Extension Error';
          testBtn.className = 'btn btn-secondary error';
          console.error('[Zetamac→Obsidian] Test error:', chrome.runtime.lastError.message);
        } else if (response && response.success) {
          if (response.method === 'native') {
            testBtn.textContent = '✅ Direct Write Success!';
            testBtn.className = 'btn btn-secondary success';
          } else {
            testBtn.textContent = '⚠️ Fallback: Downloads Folder';
            testBtn.className = 'btn btn-secondary error';
            console.warn('[Zetamac→Obsidian] Test completed but fell back to Downloads folder.');
          }
        } else {
          testBtn.textContent = '❌ Fail: Native Host Error';
          testBtn.className = 'btn btn-secondary error';
        }

        setTimeout(() => {
          testBtn.textContent = 'Test Connection';
          testBtn.className = 'btn btn-secondary';
        }, 3000);
      }
    );
  });
 
  // View Progression Dashboard logic
  const analyzeBtn = document.getElementById('analyze');
  analyzeBtn.addEventListener('click', () => {
    analyzeBtn.textContent = 'Analyzing...';
    analyzeBtn.className = 'btn btn-secondary testing';
 
    const vaultPath = vaultPathInput.value.trim();
 
    if (!vaultPath) {
      analyzeBtn.textContent = '❌ Fail: Path is empty';
      analyzeBtn.className = 'btn btn-secondary error';
      setTimeout(() => {
        analyzeBtn.textContent = '📊 View Progression Dashboard';
        analyzeBtn.className = 'btn btn-secondary';
      }, 3000);
      return;
    }
 
    chrome.runtime.sendMessage(
      {
        type: 'ANALYZE_PROGRESSION',
        vaultPath: vaultPath,
      },
      (response) => {
        if (chrome.runtime.lastError) {
          analyzeBtn.textContent = '❌ Fail: Extension Error';
          analyzeBtn.className = 'btn btn-secondary error';
          console.error('[Zetamac→Obsidian] Analysis error:', chrome.runtime.lastError.message);
        } else if (response && response.success) {
          analyzeBtn.textContent = '✅ Dashboard Opened!';
          analyzeBtn.className = 'btn btn-secondary success';
        } else {
          const errorMsg = response?.error || 'Host Error';
          // Truncate error message if it is too long for the button
          const displayError = errorMsg.length > 20 ? errorMsg.substring(0, 17) + '...' : errorMsg;
          analyzeBtn.textContent = `❌ Fail: ${displayError}`;
          analyzeBtn.className = 'btn btn-secondary error';
          console.error('[Zetamac→Obsidian] Analysis failed:', errorMsg);
        }
 
        setTimeout(() => {
          analyzeBtn.textContent = '📊 View Progression Dashboard';
          analyzeBtn.className = 'btn btn-secondary';
        }, 3000);
      }
    );
  });

  function updateMethodIndicator(vaultPath) {
    if (vaultPath && vaultPath.trim()) {
      methodIndicator.innerHTML =
        'Mode: <span class="method-native">📂 Direct write</span> → native messaging';
    } else {
      methodIndicator.innerHTML =
        'Mode: <span class="method-download">⬇️ Download</span> → Chrome downloads folder';
    }
  }
});
