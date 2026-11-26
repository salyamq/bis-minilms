(() => {
  const player = document.querySelector('[data-lecture-player]');
  if (!player) return;
  const csrf = document.querySelector('[name=csrfmiddlewaretoken]')?.value;
  const errorLabel = document.querySelector('[data-watch-error]');
  let queue = Promise.resolve();
  function resume() {
    const position = Number(player.dataset.resumePosition);
    if (position > 0 && position < player.duration - 1) player.currentTime = position;
  }
  player.addEventListener('loadedmetadata', resume, {once: true});
  if (player.readyState >= 1) resume();
  function send(action) {
    const position = player.currentTime;
    queue = queue.catch(() => {}).then(async () => {
      const response = await fetch(player.dataset.watchUrl, {
        method: 'POST', credentials: 'same-origin', keepalive: true,
        headers: {'Content-Type': 'application/json', 'X-CSRFToken': csrf},
        body: JSON.stringify({action, position})
      });
      if (!response.ok) throw new Error('Playback progress unavailable');
      const progress = await response.json();
      if (errorLabel) errorLabel.hidden = true;
      if (progress.watched) {
        const fields = document.querySelector('[data-quiz-fields]');
        if (fields) fields.disabled = false;
        const label = document.querySelector('[data-watch-status]');
        if (label) label.hidden = true;
      }
    }).catch(() => { if (errorLabel) errorLabel.hidden = false; });
  }
  player.addEventListener('playing', () => send('start'));
  player.addEventListener('pause', () => send('pause'));
  player.addEventListener('ended', () => send('pause'));
  player.addEventListener('seeked', () => send('start'));
  window.setInterval(() => { if (!player.paused && !player.seeking) send('tick'); }, 5000);
  document.addEventListener('visibilitychange', () => { if (document.hidden && !player.paused) player.pause(); });
})();
