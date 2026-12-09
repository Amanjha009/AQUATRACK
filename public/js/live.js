export function connectLiveUpdates(onChange) {
  let pill = document.getElementById('live-indicator');
  if (!pill) {
    const headerInner = document.querySelector('.header-inner');
    if (headerInner) {
      pill = document.createElement('span');
      pill.id = 'live-indicator';
      pill.className = 'live-pill live-reconnecting';
      const dot = document.createElement('span');
      dot.className = 'live-dot';
      const label = document.createElement('span');
      label.textContent = 'Reconnecting...';
      pill.appendChild(dot);
      pill.appendChild(label);
      headerInner.appendChild(pill);
    }
  }

  function setStatus(connected) {
    if (!pill) return;
    pill.className = `live-pill ${connected ? 'live-connected' : 'live-reconnecting'}`;
    const label = pill.querySelector('span:last-child');
    if (label) label.textContent = connected ? 'Live' : 'Reconnecting...';
  }

  if (typeof EventSource === 'undefined') {
    setStatus(false);
    return () => {};
  }

  let es = new EventSource('/api/stream');
  let failures = 0;
  let closed = false;

  es.onopen = () => {
    failures = 0;
    setStatus(true);
  };

  es.onmessage = async (event) => {
    try {
      const payload = JSON.parse(event.data);
      if (payload && payload.type === 'changed') {
        await onChange(payload);
        document.querySelectorAll('.card').forEach((card) => {
          card.classList.remove('card-flash');
          void card.offsetWidth;
          card.classList.add('card-flash');
        });
      }
    } catch {
      // Ignore non-JSON keepalive comments
    }
  };

  es.onerror = () => {
    failures += 1;
    setStatus(false);
    if (failures >= 3 && !closed) {
      closed = true;
      es.close();
    }
  };

  return () => {
    closed = true;
    es.close();
  };
}
