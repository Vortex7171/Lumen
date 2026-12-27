(() => {
  const $ = (id) => document.getElementById(id);
  const home = $('home-view');
  const stream = $('stream-view');
  const form = $('connect-form');
  const hostInput = $('host-id');
  const codeInput = $('access-code');
  const connectButton = $('connect-button');
  const directButton = $('direct-button');
  const serviceIndicator = $('service-indicator');
  const video = $('remote-video');
  const placeholder = $('stream-placeholder');
  const streamError = $('stream-error');
  const status = $('stream-status');
  const controlToggle = $('control-enabled');
  let audioAvailable = false;
  let activeEncoder = "software";
  const routeLabel = (route) => `${route} · ${activeEncoder.toUpperCase()} · ${audioAvailable ? "Audio" : "Video only"}`;
  let localHost = false;
  let socket = null;
  let pc = null;
  let inputChannel = null;
  let peerId = null;
  let inputAvailable = false;
  let remoteStream = null;
  let forceMediaRelay = false;
  let currentDirect = false;
  let reconnectAttempts = 0;
  let reconnectTimer = null;
  let statsTimer = null;
  let lastBytes = 0;
  let lastStatsAt = 0;
  let lastPointerSend = 0;
  let localHostId = "";
  const query = new URLSearchParams(window.location.search);
  const embedded = query.get('embed') === '1';
  if (embedded) document.body.classList.add('lumen-embed');
  const initialHostId = query.get("host_id");
  if (initialHostId) hostInput.value = initialHostId;
  const deviceId = (() => {
    let value = localStorage.getItem("lumen-device-id");
    if (!value) {
      value = "lumen-" + Array.from({ length: 4 }, () => Math.random().toString(36).slice(2, 10)).join("");
      localStorage.setItem("lumen-device-id", value);
    }
    return value;
  })();
  const deviceName = localStorage.getItem("lumen-device-name") ||
    (navigator.userAgentData?.platform || navigator.platform || "This device").slice(0, 64);
  const tokenKey = (hostId) => "lumen-device-token:" + String(hostId || "").toLowerCase();
  const getToken = (hostId) => hostId ? localStorage.getItem(tokenKey(hostId)) || "" : "";
  const activeHostId = () => localHost ? localHostId : hostInput.value.trim().toLowerCase();
  const updatePairingUi = () => {
    const paired = Boolean(getToken(activeHostId()));
    const label = $("access-code-label");
    if (label) label.style.display = paired ? "none" : "";
    codeInput.style.display = paired ? "none" : "";
    codeInput.required = !paired;
    if (paired) codeInput.value = "";
    codeInput.placeholder = paired ? "This device is paired" : "ABCD-EFGH-JKLM";
    const note = document.querySelector(".form-footnote");
    if (note) note.textContent = paired
      ? "This device is trusted by the host. You can reconnect without entering the pairing code."
      : "Enter the pairing code shown in the host app. Lumen will remember this device after pairing.";
  };

  const setService = (kind, message) => {
    serviceIndicator.className = `service-indicator ${kind || ''}`;
    serviceIndicator.innerHTML = `<i></i> ${message}`;
  };

  fetch('/api/health', { cache: 'no-store' }).then(async (response) => {
    if (!response.ok) throw new Error('offline');
    const data = await response.json();
    setService('online', localHost ? 'Local host ready' : 'Relay online');
    if (typeof data.online_hosts === 'number') setService('online', `${data.online_hosts} host${data.online_hosts === 1 ? '' : 's'} online`);
  }).catch(() => setService('', 'Ready to connect'));

  fetch('/api/info', { cache: 'no-store' }).then(async (response) => {
    if (!response.ok) {
      if (embedded && window.parent !== window) window.parent.postMessage({ type: 'lumen-ready' }, '*');
      return;
    }
    const info = await response.json();
    localHost = true;
    localHostId = info.host_id || "";
    $('local-notice').classList.remove('hidden');
    $('host-id-label').textContent = 'HOST ID (REMOTE CONNECTION)';
    hostInput.value = info.host_id || '';
    hostInput.readOnly = true;
    directButton.textContent = 'Connect directly to this computer';
    setService('online', 'Local host ready');
    updatePairingUi();
    if (embedded && window.parent !== window) window.parent.postMessage({ type: 'lumen-ready' }, '*');
  }).catch(() => {
    localHost = false;
    updatePairingUi();
    if (embedded && window.parent !== window) window.parent.postMessage({ type: 'lumen-ready' }, '*');
  });
  updatePairingUi();

  function showError(message) {
    streamError.textContent = message || 'The connection failed.';
    if ((message || "").toLowerCase().includes("not paired")) {
      const hostId = activeHostId();
      if (hostId) localStorage.removeItem(tokenKey(hostId));
      updatePairingUi();
    }
    streamError.classList.remove('hidden');
    placeholder.classList.add('hidden');
    status.textContent = 'Connection failed';
    if (embedded && window.parent !== window) window.parent.postMessage({ type: 'lumen-error', message: streamError.textContent }, '*');
  }

  function stopStats() {
    if (statsTimer) clearInterval(statsTimer);
    statsTimer = null;
  }

  async function disconnect({ preserveRetry = false } = {}) {
    if (reconnectTimer) clearTimeout(reconnectTimer);
    reconnectTimer = null;
    if (!preserveRetry) reconnectAttempts = 0;
    stopStats();
    try { socket?.send(JSON.stringify({ type: 'close' })); } catch (_) {}
    try { socket?.close(); } catch (_) {}
    try { pc?.close(); } catch (_) {}
    socket = null;
    pc = null;
    inputChannel = null;
    remoteStream = null;
    forceMediaRelay = false;
    video.srcObject = null;
    peerId = null;
    inputAvailable = false;
    audioAvailable = false;
    activeEncoder = "software";
    video.muted = true;
    video.volume = 1;
    $('audio-mute-button').disabled = true;
    $('audio-mute-button').textContent = 'Enable audio';
    $('audio-volume').disabled = true;
    window.__joinedIceServers = [];
    lastBytes = 0;
    lastStatsAt = 0;
    home.classList.remove('hidden');
    stream.classList.add('hidden');
    controlToggle.checked = false;
    $('stats-panel').classList.add('hidden');
    streamError.classList.add('hidden');
    if (embedded && !preserveRetry && window.parent !== window) window.parent.postMessage({ type: 'lumen-disconnected' }, '*');
  }

  function sendInput(payload) {
    if (!controlToggle.checked || !inputAvailable || !inputChannel || inputChannel.readyState !== 'open') return;
    try { inputChannel.send(JSON.stringify(payload)); } catch (_) {}
  }

  async function startStats() {
    stopStats();
    statsTimer = setInterval(async () => {
      if (!pc) return;
      try {
        const report = await pc.getStats();
        let inbound = null;
        let pair = null;
        const candidates = new Map();
        report.forEach((item) => {
          if (item.type === 'inbound-rtp' && (item.kind === 'video' || item.mediaType === 'video')) inbound = item;
          if (item.type === 'candidate-pair' && item.state === 'succeeded' && (item.nominated || item.selected)) pair = item;
          if (item.type === 'local-candidate' || item.type === 'remote-candidate') candidates.set(item.id, item);
        });
        const now = performance.now();
        const bytes = inbound?.bytesReceived || 0;
        const mbps = lastStatsAt ? ((bytes - lastBytes) * 8 / Math.max(1, now - lastStatsAt) / 1000).toFixed(1) : '—';
        lastStatsAt = now;
        lastBytes = bytes;
        const fps = Number.isFinite(inbound?.framesPerSecond) ? `${Math.round(inbound.framesPerSecond)} fps` : '—';
        const rtt = Number.isFinite(pair?.currentRoundTripTime) ? `${Math.round(pair.currentRoundTripTime * 1000)} ms` : '—';
        const jitter = Number.isFinite(inbound?.jitter) ? `${(inbound.jitter * 1000).toFixed(1)} ms` : '—';
        const packetTotal = (inbound?.packetsReceived || 0) + (inbound?.packetsLost || 0);
        const packetLoss = packetTotal > 0
          ? `${((inbound.packetsLost || 0) / packetTotal * 100).toFixed(2)}%`
          : '—';
        const decodeTime = inbound?.framesDecoded > 0 && Number.isFinite(inbound?.totalDecodeTime)
          ? `${(inbound.totalDecodeTime / inbound.framesDecoded * 1000).toFixed(1)} ms`
          : '—';
        const resolution = inbound?.frameWidth && inbound?.frameHeight
          ? `${inbound.frameWidth} × ${inbound.frameHeight}`
          : '—';
        const localCandidate = pair ? candidates.get(pair.localCandidateId) : null;
        const remoteCandidate = pair ? candidates.get(pair.remoteCandidateId) : null;
        const viaTurn = localCandidate?.candidateType === 'relay' || remoteCandidate?.candidateType === 'relay';
        if (!localHost && pc.connectionState === 'connected') {
          $('stream-route').textContent = routeLabel(viaTurn ? 'Relayed through TURN' : 'Direct WebRTC path');
        }
        $('stats-panel').textContent = [
          `FPS       ${fps}`,
          `Bitrate   ${mbps} Mbps`,
          `RTT       ${rtt}`,
          `Jitter    ${jitter}`,
          `Loss      ${packetLoss}`,
          `Decode    ${decodeTime}`,
          `Video     ${resolution}`,
          `Route     ${viaTurn ? 'TURN relay' : 'Direct'}`,
          `State     ${pc.connectionState}`,
        ].join('\n');
      } catch (_) {}
    }, 1000);
  }

  async function waitForIceGathering(connection) {
    if (connection.iceGatheringState === 'complete') return;
    await Promise.race([
      new Promise((resolve) => connection.addEventListener('icegatheringstatechange', () => {
        if (connection.iceGatheringState === 'complete') resolve();
      })),
      new Promise((resolve) => setTimeout(resolve, 8000)),
    ]);
  }

  async function onMessage(message) {
    if (message.type === 'error') {
      showError(message.message);
      return;
    }
    if (message.type === 'device_trusted') {
      const hostId = activeHostId();
      if (hostId && message.token) {
        localStorage.setItem(tokenKey(hostId), message.token);
        updatePairingUi();
        setService('online', 'This device is paired');
      }
      return;
    }
    if (message.type === 'joined') {
      peerId = message.peer_id || 'local';
      forceMediaRelay = Boolean(message.force_media_relay) && !localHost;
      $('stream-name').textContent = message.host_name || 'Remote computer';
      $('stream-route').textContent = routeLabel(localHost
        ? 'Direct local network'
        : forceMediaRelay ? 'Using your encrypted TURN media relay' : 'Negotiating the best route');
      status.textContent = 'Creating encrypted stream…';
      return;
    }
    if (message.type === 'offer') {
      if (pc) pc.close();
      inputAvailable = Boolean(message.input_available);
      audioAvailable = Boolean(message.audio_available);
      activeEncoder = String(message.video_encoder || "software").toLowerCase();
      $('audio-mute-button').disabled = !audioAvailable;
      $('audio-volume').disabled = !audioAvailable;
      video.volume = Number($('audio-volume').value || 1);
      video.muted = true;
      $('audio-mute-button').textContent = 'Enable audio';
      const rtcConfig = { iceServers: message.ice_servers || [] };
      // Internet sessions can be pinned to TURN. LAN sessions intentionally remain direct.
      if (!rtcConfig.iceServers.length && window.__joinedIceServers) rtcConfig.iceServers = window.__joinedIceServers;
      if (forceMediaRelay && rtcConfig.iceServers.length) rtcConfig.iceTransportPolicy = 'relay';
      remoteStream = new MediaStream();
      pc = new RTCPeerConnection(rtcConfig);
      pc.ontrack = (event) => {
        if (!remoteStream) remoteStream = new MediaStream();
        if (!remoteStream.getTracks().some((track) => track.id === event.track.id)) {
          remoteStream.addTrack(event.track);
        }
        video.srcObject = remoteStream;
        video.muted = true;
        video.play().catch(() => {});
        placeholder.classList.add('hidden');
        status.textContent = message.audio_error
          ? 'Video streaming · audio unavailable'
          : audioAvailable ? 'Video + audio streaming' : 'Video streaming';
        $('stream-route').textContent = routeLabel(localHost
          ? 'Direct local network'
          : forceMediaRelay ? 'Relayed through TURN' : 'Finding the best WebRTC route');
      };
      if (message.audio_error) console.warn('Lumen audio capture warning:', message.audio_error);
      pc.ondatachannel = (event) => {
        if (event.channel.label === 'input') inputChannel = event.channel;
      };
      pc.onconnectionstatechange = () => {
        const connectionState = pc?.connectionState || 'closed';
        status.textContent = connectionState === 'connected' ? 'Streaming' : `Connection ${connectionState}`;
        if (connectionState === 'connected') {
          if (embedded && window.parent !== window) window.parent.postMessage({ type: 'lumen-connected' }, '*');
          reconnectAttempts = 0;
          $('stream-route').textContent = routeLabel(forceMediaRelay ? 'Relayed through TURN' : 'WebRTC path connected');
        } else if (connectionState === 'failed') {
          if (reconnectAttempts < 1 && socket && socket.readyState < WebSocket.CLOSING) {
            reconnectAttempts += 1;
            status.textContent = 'Connection lost · retrying once…';
            reconnectTimer = setTimeout(() => {
              if (!stream.classList.contains('hidden')) connect({ direct: currentDirect, retry: true });
            }, 1500);
          } else {
            showError(forceMediaRelay
              ? 'The TURN media relay could not establish a path. Check that TURN ports and the external address are configured.'
              : 'The direct connection failed. Check UDP connectivity and make sure your VPS TURN relay is running.');
          }
        }
      };
      await pc.setRemoteDescription({ type: message.sdp_type || 'offer', sdp: message.sdp });
      const answer = await pc.createAnswer();
      await pc.setLocalDescription(answer);
      await waitForIceGathering(pc);
      socket.send(JSON.stringify({ type: 'answer', sdp: pc.localDescription.sdp }));
      startStats();
      return;
    }
  }

  async function connect({ direct = false, retry = false } = {}) {
    if (!retry) {
      currentDirect = direct;
      reconnectAttempts = 0;
    }
    const hostId = direct ? localHostId : hostInput.value.trim().toLowerCase();
    const savedToken = getToken(hostId);
    if (!savedToken && !codeInput.value.trim()) {
      codeInput.style.display = "";
      $("access-code-label").style.display = "";
      codeInput.required = true;
      codeInput.focus();
      return;
    }
    if (socket || pc) await disconnect({ preserveRetry: retry });
    streamError.classList.add('hidden');
    window.__joinedIceServers = [];
    inputAvailable = false;
    audioAvailable = false;
    activeEncoder = "software";
    forceMediaRelay = false;
    remoteStream = null;
    peerId = null;
    placeholder.classList.remove('hidden');
    $('stream-name').textContent = direct ? 'Local computer' : 'Remote computer';
    $('stream-route').textContent = 'Establishing connection…';
    $('stream-status').textContent = 'Connecting';
    home.classList.add('hidden');
    stream.classList.remove('hidden');
    connectButton.disabled = true;
    let endpoint;
    if (direct) {
      endpoint = `${location.protocol === 'https:' ? 'wss:' : 'ws:'}//${location.host}/ws/local`;
    } else {
      endpoint = `${location.protocol === 'https:' ? 'wss:' : 'ws:'}//${location.host}/v1/signal/client`;
    }
    try {
      socket = new WebSocket(endpoint);
      socket.onopen = () => {
        const credentials = {
          device_id: deviceId,
          device_name: deviceName,
          device_token: savedToken,
          access_code: savedToken ? "" : codeInput.value.trim().toUpperCase(),
        };
        if (direct) {
          socket.send(JSON.stringify(credentials));
        } else {
          socket.send(JSON.stringify({
            op: "join",
            host_id: hostId,
            ...credentials,
          }));
        }
      };
      socket.onmessage = async (event) => {
        try {
          const message = JSON.parse(event.data);
          if (message.ice_servers) window.__joinedIceServers = message.ice_servers;
          await onMessage(message);
        } catch (error) {
          console.error(error);
          showError(`Could not process the streaming handshake: ${error.message}`);
        }
      };
      socket.onerror = () => showError('Could not reach the host or relay service. Check the address and try again.');
      socket.onclose = () => {
        if (pc && pc.connectionState !== 'connected') showError('The signalling connection closed before streaming started.');
      };
    } catch (error) {
      showError(error.message);
    } finally {
      connectButton.disabled = false;
    }
  }

  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const hostId = localHost ? localHostId : hostInput.value.trim().toLowerCase();
    if (!getToken(hostId) && !codeInput.value.trim()) {
      updatePairingUi();
      codeInput.focus();
      return;
    }
    if (localHost) connect({ direct: true });
    else if (hostId) connect({ direct: false });
  });
  directButton.addEventListener('click', () => {
    if (!localHost) {
      const lanUrl = window.prompt('Enter the host LAN address (for example http://192.168.1.20:47821):');
      if (!lanUrl) return;
      try {
        const parsed = new URL(lanUrl);
        if (!['http:', 'https:'].includes(parsed.protocol)) throw new Error('Use an http:// or https:// address.');
        window.location.assign(parsed.toString());
      } catch (error) {
        window.alert(error.message || 'That address is not valid.');
      }
      return;
    }
    if (!getToken(localHostId) && !codeInput.value.trim()) {
      codeInput.style.display = "";
      $("access-code-label").style.display = "";
      codeInput.focus();
      return;
    }
    connect({ direct: true });
  });
  $('disconnect-button').addEventListener('click', disconnect);
  $('fullscreen-button').addEventListener('click', () => {
    const target = $('video-stage');
    if (!document.fullscreenElement) target.requestFullscreen?.(); else document.exitFullscreen?.();
  });
  $('stats-button').addEventListener('click', () => $('stats-panel').classList.toggle('hidden'));
  $('audio-mute-button').addEventListener('click', () => {
    video.muted = !video.muted;
    $('audio-mute-button').textContent = video.muted ? 'Enable audio' : 'Mute';
  });
  $('audio-volume').addEventListener('input', () => {
    video.volume = Number($('audio-volume').value);
    if (video.volume > 0) video.muted = false;
    $('audio-mute-button').textContent = video.muted ? 'Enable audio' : 'Mute';
  });
  controlToggle.addEventListener('change', () => {
    if (controlToggle.checked && !inputAvailable) {
      controlToggle.checked = false;
      status.textContent = 'Host has remote control disabled';
    }
  });
  video.addEventListener('mousemove', (event) => {
    const now = performance.now();
    if (now - lastPointerSend < 33) return;
    lastPointerSend = now;
    const rect = video.getBoundingClientRect();
    sendInput({ event: 'move', x: (event.clientX - rect.left) / rect.width, y: (event.clientY - rect.top) / rect.height });
  });
  video.addEventListener('mousedown', (event) => {
    if (event.button === 0) sendInput({ event: 'click', button: 'left' });
    if (event.button === 1) sendInput({ event: 'click', button: 'middle' });
    if (event.button === 2) sendInput({ event: 'click', button: 'right' });
  });
  video.addEventListener('contextmenu', (event) => event.preventDefault());
  video.addEventListener('wheel', (event) => sendInput({ event: 'scroll', delta: Math.sign(event.deltaY) * -2 }), { passive: true });
  document.addEventListener('keydown', (event) => {
    if (stream.classList.contains('hidden') || ['INPUT', 'TEXTAREA'].includes(document.activeElement?.tagName)) return;
    const map = { Enter: 'enter', Escape: 'escape', Tab: 'tab', Backspace: 'backspace', Delete: 'delete', ' ': 'space', ArrowUp: 'up', ArrowDown: 'down', ArrowLeft: 'left', ArrowRight: 'right', Home: 'home', End: 'end', PageUp: 'pageup', PageDown: 'pagedown' };
    const key = map[event.key] || (/^F([1-9]|1[0-2])$/.test(event.key) ? event.key.toLowerCase() : null);
    if (key) { event.preventDefault(); sendInput({ event: 'key', key }); }
    else if (event.key.length === 1 && !event.ctrlKey && !event.metaKey && !event.altKey) sendInput({ event: 'text', value: event.key });
  });
  if ('serviceWorker' in navigator) navigator.serviceWorker.register('/static/sw.js').catch(() => {});
})();
