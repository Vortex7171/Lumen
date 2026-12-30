(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const query = new URLSearchParams(location.search);
  const video = $("video");
  const stream = $("stream-view");

  // Where signalling goes: a LAN host, an explicit relay, or whoever served this page.
  const lan = query.get("lan") || "";
  const relay = query.get("relay") || "";
  let localInfo = null;
  let socket = null;
  let session = null;
  let attempts = 0;
  let pc = null;
  let channel = null;
  let files = null;
  let sending = false;
  let lastPad = "";
  let hostCaptured = false;
  let releasing = false;
  let statsTimer = null;
  let retries = 0;
  let allowInput = false;
  let monitors = [];
  let wanted = false;
  let remoteCursor = null;
  let encoder = "";
  let adapted = null; // Mbps in use while auto bitrate is below the chosen value
  let badSeconds = 0;
  let goodSeconds = 0;
  let pendingCode = query.get("code") || "";

  const store = {
    get(key, fallback = "") { try { return localStorage.getItem(key) ?? fallback; } catch { return fallback; } },
    set(key, value) { try { localStorage.setItem(key, value); } catch { /* storage unavailable */ } },
    remove(key) { try { localStorage.removeItem(key); } catch { /* storage unavailable */ } },
  };
  let deviceId = store.get("lumen-device-id");
  if (!deviceId) {
    deviceId = "lumen-" + crypto.getRandomValues(new Uint32Array(4)).join("-");
    store.set("lumen-device-id", deviceId);
  }
  const deviceName = (navigator.userAgentData?.platform || navigator.platform || "Lumen viewer").slice(0, 64);

  const hex = (buffer) => [...new Uint8Array(buffer)].map((byte) => byte.toString(16).padStart(2, "0")).join("");
  const bytes = (text) => new TextEncoder().encode(text);
  const hmacKey = (raw) => crypto.subtle.importKey("raw", raw, { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  // Must match lumen/e2e.py: the secret never leaves this computer, only proofs made with it.
  const sign = async (key, ...parts) =>
    hex(await crypto.subtle.sign("HMAC", key, bytes(parts.map((part) => bytes(part).length + ":" + part).join(""))));
  const unhex = (text) => Uint8Array.from(text.match(/../g), (pair) => parseInt(pair, 16));
  async function pairingKey(code, nonce) {
    const base = await crypto.subtle.importKey("raw", bytes(code.trim().toUpperCase().replaceAll(" ", "")), "PBKDF2", false, ["deriveBits"]);
    const bits = await crypto.subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt: bytes("lumen-pair-v1|" + nonce), iterations: 200000 }, base, 256);
    return hmacKey(bits);
  }

  const hostId = () => $("host-id").value.trim().toLowerCase();
  const direct = () => Boolean(lan || localInfo);
  const tokenKey = () => "lumen-device-key:" + (hostId() || lan.toLowerCase());
  const socketBase = (url) => url.replace(/\/+$/, "").replace(/^http/, "ws");

  function endpoint() {
    if (lan) return socketBase(lan) + "/ws/local";
    if (relay) return socketBase(relay).replace(/\/v1\/signal$/, "") + "/v1/signal/client";
    const origin = location.origin.replace(/^http/, "ws");
    return origin + (localInfo ? "/ws/local" : "/v1/signal/client");
  }

  function toast(message) {
    $("toast").textContent = message;
    $("toast").hidden = false;
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => { $("toast").hidden = true; }, 2800);
  }

  function setStatus(message) {
    $("status-text").textContent = message;
    $("overlay-status").hidden = !message;
  }

  function teardown() {
    attempts += 1;
    clearInterval(statsTimer);
    if (socket) { socket.onclose = socket.onerror = socket.onmessage = null; socket.close(); }
    pc?.close();
    socket = pc = channel = files = null;
    sending = false;
    lastPad = "";
    hostCaptured = false;
    remoteCursor = null;
    adapted = null;
    badSeconds = goodSeconds = 0;
    $("cursor").hidden = true;
    $("stats").replaceChildren();
    video.srcObject = null;
  }

  function showConnect(error = "") {
    wanted = false;
    teardown();
    unlockMouse();
    stream.hidden = true;
    $("panel").hidden = true;
    $("connect-view").hidden = false;
    $("connect-error").textContent = error;
    $("connect-error").hidden = !error;
    $("code-field").hidden = Boolean(store.get(tokenKey()));
    $("host-field").hidden = direct();
  }

  function fail(message) {
    if ((message || "").toLowerCase().includes("not paired")) store.remove(tokenKey());
    showConnect(message || "The connection failed.");
  }

  function lost() {
    if (!wanted) return;
    if (retries >= 3) return fail("Lost the connection. Check both computers are online, then try again.");
    retries += 1;
    teardown();
    setStatus(`Reconnecting (${retries} of 3)`);
    setTimeout(() => { if (wanted) connect(); }, 1500 * retries);
  }

  async function connect() {
    teardown();
    wanted = true;
    $("connect-view").hidden = true;
    stream.hidden = false;
    setStatus(retries ? `Reconnecting (${retries} of 3)` : "Connecting");
    if (!crypto.subtle) return fail("Browsers only allow encrypted sessions over HTTPS. Use the Lumen app instead.");
    const attempt = ++attempts;
    const saved = store.get(tokenKey());
    const storeAs = tokenKey();
    const clientNonce = hex(crypto.getRandomValues(new Uint8Array(16)));
    const key = saved ? await hmacKey(unhex(saved)) : await pairingKey(pendingCode, clientNonce);
    const proof = await sign(key, "join", deviceId, clientNonce);
    if (attempt !== attempts || !wanted) return;
    session = { key, clientNonce, storeAs, newKey: saved ? "" : await sign(key, "device", deviceId, clientNonce) };
    let forceRelay = false;
    let iceServers = [];
    try {
      socket = new WebSocket(endpoint());
    } catch {
      return fail("That address is not valid.");
    }
    const credentials = {
      device_id: deviceId,
      device_name: deviceName,
      auth: { mode: saved ? "device" : "pair", nonce: clientNonce, proof },
    };
    socket.onopen = () => socket.send(JSON.stringify(direct() ? credentials : { op: "join", host_id: hostId(), ...credentials }));
    socket.onerror = () => { if (!pc) fail("Could not reach the computer or relay. Check the address and your internet."); };
    socket.onclose = () => { if (wanted && pc?.connectionState !== "connected") lost(); };
    socket.onmessage = async (event) => {
      try {
        const message = JSON.parse(event.data);
        if (message.type === "error") return fail(message.message);
        if (message.type === "joined") {
          iceServers = message.ice_servers || [];
          forceRelay = Boolean(message.force_media_relay) && !direct();
          $("peer-name").textContent = query.get("name") || message.host_name || "Remote computer";
          setStatus("Starting the stream");
        }
        if (message.type === "offer") await answer(message, iceServers, forceRelay);
      } catch (error) {
        console.error(error);
        fail("Could not start the stream: " + error.message);
      }
    };
  }

  async function answer(offer, iceServers, forceRelay) {
    const { key, clientNonce } = session;
    if (!offer.nonce || offer.mac !== await sign(key, "offer", clientNonce, offer.nonce, offer.sdp)) {
      throw new Error("the other computer could not be verified. The connection may be tampered with.");
    }
    pc?.close();
    const connection = new RTCPeerConnection({ iceServers, iceTransportPolicy: forceRelay ? "relay" : "all" });
    pc = connection;
    const media = new MediaStream();
    connection.ontrack = ({ track, receiver }) => {
      // Ask for no playout buffering: latency matters more than smoothing here.
      if ("jitterBufferTarget" in receiver) receiver.jitterBufferTarget = 0;
      if ("playoutDelayHint" in receiver) receiver.playoutDelayHint = 0;
      media.addTrack(track);
      video.srcObject = media;
      video.play().catch(() => {});
    };
    connection.ondatachannel = ({ channel: incoming }) => {
      if (incoming.label === "files") {
        files = incoming;
        files.onmessage = onFileMessage;
        updateControlUi();
        return;
      }
      channel = incoming;
      channel.onmessage = onHostMessage;
      const hello = () => { send({ event: "hello" }); applySettings(); };
      if (channel.readyState === "open") hello(); else channel.onopen = hello;
    };
    connection.onconnectionstatechange = () => {
      if (connection !== pc) return;
      if (connection.connectionState === "connected") {
        retries = 0;
        // Paired only once the verified connection is up.
        if (session.newKey) store.set(session.storeAs, session.newKey);
        setStatus("");
        applySound();
        video.focus();
      } else if (connection.connectionState === "failed") lost();
    };
    if (offer.audio_error) toast("The other computer could not capture audio.");
    await connection.setRemoteDescription({ type: "offer", sdp: offer.sdp });
    await connection.setLocalDescription(await connection.createAnswer());
    // Send as soon as candidates are in; do not wait on an unreachable STUN server.
    await new Promise((resolve) => {
      if (connection.iceGatheringState === "complete") return resolve();
      connection.addEventListener("icegatheringstatechange", () => connection.iceGatheringState === "complete" && resolve());
      setTimeout(resolve, 2500);
    });
    const sdp = connection.localDescription.sdp;
    const mac = await sign(key, "answer", clientNonce, offer.nonce, offer.sdp, sdp);
    if (connection === pc) socket.send(JSON.stringify({ type: "answer", sdp, mac }));
    startStats();
  }

  function send(payload) {
    if (channel?.readyState === "open") channel.send(JSON.stringify(payload));
  }

  const controlling = () => allowInput && $("control").checked && !stream.hidden && $("panel").hidden;
  const sendInput = (payload) => { if (controlling()) send(payload); };

  // Games hide the pointer and want movement, not positions. "Automatic" follows the other computer.
  const relative = () => $("mouse-mode").value === "game" || ($("mouse-mode").value === "auto" && hostCaptured);

  function lockMouse() {
    if (document.pointerLockElement === video) return;
    const plain = () => video.requestPointerLock()?.catch?.(() => {});
    // Raw movement, without this computer's pointer acceleration, where the system offers it.
    video.requestPointerLock({ unadjustedMovement: true })?.catch?.((error) => { if (error.name === "NotSupportedError") plain(); });
  }

  function unlockMouse() {
    if (!document.pointerLockElement) return;
    releasing = true;
    document.exitPointerLock();
  }

  function followCapture(captured) {
    if (captured === hostCaptured) return;
    hostCaptured = captured;
    updateControlUi();
    if ($("mouse-mode").value !== "auto" || !controlling()) return;
    if (!captured) return unlockMouse();
    lockMouse();
    setTimeout(() => { if (hostCaptured && !document.pointerLockElement) toast("Click the picture to capture your mouse."); }, 300);
  }

  function updateControlUi() {
    $("input-note").hidden = allowInput;
    $("input-section").querySelectorAll("input, select, button").forEach((item) => { item.disabled = !allowInput; });
    stream.classList.toggle("controlling", allowInput && $("control").checked);
    stream.classList.toggle("desktop-mouse", !relative());
    $("sensitivity-value").textContent = Number($("sensitivity").value).toFixed(2) + "×";
  }

  function onHostMessage({ data }) {
    const message = JSON.parse(data);
    if (message.type === "clipboard") {
      navigator.clipboard.writeText(message.value).then(() => toast("Copied their clipboard."), () => toast("Clipboard access was blocked."));
      return;
    }
    if (message.type === "cursor") {
      remoteCursor = message;
      followCapture(Boolean(message.captured));
      drawCursor();
      return;
    }
    if (message.type === "notice") return toast(message.message);
    if (message.type !== "state") return;
    encoder = message.encoder;
    allowInput = message.allow_input;
    monitors = message.monitors;
    const box = $("monitors");
    box.replaceChildren(...monitors.map((monitor) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "btn";
      button.textContent = `${monitor.id}: ${monitor.width}×${monitor.height}`;
      button.setAttribute("aria-pressed", String(monitor.id === message.monitor));
      button.onclick = () => send({ event: "config", monitor: monitor.id });
      return button;
    }));
    for (const option of $("fps").options) option.disabled = Number(option.value) > message.limits.fps;
    for (const option of $("max-width").options) option.disabled = Number(option.value) > message.limits.max_width;
    $("max-width").value = String(message.max_width);
    $("fps").value = String(message.fps);
    if (adapted === null) $("bitrate").value = String(Math.round(message.bitrate_kbps / 1000));
    applyView();
  }

  // Stream and viewer preferences persist between sessions.
  const preferences = ["max-width", "fps", "bitrate", "fit", "volume", "mouse-mode", "sensitivity", "audio-on", "control", "show-stats", "auto-bitrate"];
  for (const id of preferences) {
    const element = $(id);
    // Older versions saved "desktop" as the mouse mode, which would switch off automatic capture.
    const saved = id === "mouse-mode" ? store.get("lumen-pref-mouse", null) : store.get("lumen-pref-" + id, null);
    if (saved !== null) {
      if (element.type === "checkbox") element.checked = saved === "1"; else element.value = saved;
    }
    element.addEventListener("change", () => store.set("lumen-pref-" + (id === "mouse-mode" ? "mouse" : id), element.type === "checkbox" ? (element.checked ? "1" : "0") : element.value));
  }

  function applySettings() {
    // Unsaved choices keep whatever the host is configured for.
    const config = { event: "config" };
    const bitrate = store.get("lumen-pref-bitrate", null);
    if (bitrate !== null) config.bitrate_kbps = Number(bitrate) * 1000;
    const width = store.get("lumen-pref-max-width", null);
    if (width !== null) config.max_width = Number(width);
    const fps = store.get("lumen-pref-fps", null);
    if (fps !== null) config.fps = Number(fps);
    send(config);
  }

  function applySound() {
    video.volume = Number($("volume").value);
    video.muted = !$("audio-on").checked;
    video.play().catch(() => { video.muted = true; video.play().catch(() => {}); });
  }

  function applyView() {
    video.style.objectFit = $("fit").value;
    $("bitrate-value").textContent = $("bitrate").value + " Mbps";
    $("stats").hidden = !$("show-stats").checked;
    updateControlUi();
  }

  function renderStats(items) {
    $("stats").replaceChildren(...items.map(([label, value, level]) => {
      const item = document.createElement("span");
      const figure = document.createElement("b");
      figure.textContent = value;
      if (level) figure.className = level;
      item.append(label, figure);
      return item;
    }));
  }

  // Green until the first threshold, amber up to the second, red beyond.
  const grade = (value, warn, bad) => (value >= bad ? "bad" : value >= warn ? "warn" : "");

  // The slider is the ceiling: back off quickly on packet loss, climb back slowly.
  function adaptBitrate(loss) {
    const ceiling = Number($("bitrate").value);
    if (!$("auto-bitrate").checked) return;
    badSeconds = loss > 3 ? badSeconds + 1 : 0;
    goodSeconds = loss < 0.5 ? goodSeconds + 1 : 0;
    const current = adapted ?? ceiling;
    let next = current;
    if (badSeconds >= 3) next = Math.max(3, Math.round(current * 0.7));
    else if (adapted !== null && goodSeconds >= 10) next = Math.min(ceiling, Math.ceil(current * 1.2));
    if (next === current) return;
    badSeconds = goodSeconds = 0;
    adapted = next < ceiling ? next : null;
    send({ event: "config", bitrate_kbps: next * 1000 });
    toast(`Bitrate ${next < current ? "lowered" : "raised"} to ${next} Mbps.`);
  }

  function startStats() {
    clearInterval(statsTimer);
    let previous = null;
    statsTimer = setInterval(async () => {
      if (!pc) return;
      const report = [...(await pc.getStats()).values()];
      const inbound = report.find((item) => item.type === "inbound-rtp" && item.kind === "video");
      const pair = report.find((item) => item.type === "candidate-pair" && item.nominated && item.state === "succeeded");
      if (!inbound) return;
      const now = performance.now();
      const last = previous || { at: now - 1000, bytes: 0, frames: 0, lost: 0, received: 0, dropped: 0, decode: 0 };
      previous = {
        at: now, bytes: inbound.bytesReceived, frames: inbound.framesDecoded, lost: inbound.packetsLost || 0,
        received: inbound.packetsReceived, dropped: inbound.framesDropped || 0, decode: inbound.totalDecodeTime || 0,
      };
      const seconds = (now - last.at) / 1000;
      const local = report.find((item) => item.id === pair?.localCandidateId);
      const remote = report.find((item) => item.id === pair?.remoteCandidateId);
      const route = [local, remote].some((item) => item?.candidateType === "relay") ? "Relayed"
        : remote?.address?.includes(":") ? "Direct (IPv6)" : "Direct";
      const ping = pair?.currentRoundTripTime != null ? Math.round(pair.currentRoundTripTime * 1000) : null;
      $("route").textContent = route + (ping != null ? ` · ${ping} ms` : "");

      // Loss and drops are for the last second, so a past hiccup does not linger.
      const lost = Math.max(0, previous.lost - last.lost);
      const loss = lost / Math.max(1, lost + previous.received - last.received) * 100;
      const frames = previous.frames - last.frames;
      const dropped = Math.max(0, previous.dropped - last.dropped);
      const jitter = (inbound.jitter || 0) * 1000;
      adaptBitrate(loss);
      renderStats([
        ["Ping", ping != null ? ping + " ms" : "?", grade(ping, 60, 120)],
        ["Loss", loss.toFixed(1) + "%", grade(loss, 0.5, 3)],
        ["Dropped", String(dropped), grade(dropped, 1, 10)],
        ["Jitter", jitter.toFixed(1) + " ms", grade(jitter, 10, 30)],
        ["FPS", String(Math.round(frames / seconds))],
        ["Bitrate", ((previous.bytes - last.bytes) * 8 / seconds / 1e6).toFixed(1) + " Mbps"],
        ["Decode", frames ? ((previous.decode - last.decode) / frames * 1000).toFixed(1) + " ms" : "?"],
        ["Video", `${inbound.frameWidth || "?"}×${inbound.frameHeight || "?"}`],
        ["Encoder", encoder || "?"],
        ["Route", route],
      ]);
    }, 1000);
  }

  // Shown only when your own pointer is not already sitting on the remote one.
  function drawCursor() {
    const needed = remoteCursor?.visible && !remoteCursor.captured && (!controlling() || document.pointerLockElement === video);
    $("cursor").hidden = !needed;
    if (!needed) return;
    const { box, width, height, scale } = pictureBox();
    $("cursor").style.left = box.left + (box.width - width * scale) / 2 + remoteCursor.x * width * scale + "px";
    $("cursor").style.top = box.top + (box.height - height * scale) / 2 + remoteCursor.y * height * scale + "px";
  }

  function onFileMessage({ data }) {
    const message = JSON.parse(data);
    if (message.type === "file_done") toast(`${message.name} saved to ${message.folder}`);
    if (message.type === "file_error") toast(message.message);
  }

  // One file at a time, pausing whenever the channel has enough queued.
  async function sendFiles(list) {
    const target = files;
    if (!list.length) return;
    if (target?.readyState !== "open") return toast("Turn on remote control on the other computer to send files.");
    if (sending) return toast("Wait for the current file to finish.");
    sending = true;
    try {
      for (const file of list) {
        target.send(JSON.stringify({ event: "start", name: file.name, size: file.size }));
        let shown = 0;
        for (let offset = 0; offset < file.size; offset += 16384) {
          const chunk = await file.slice(offset, offset + 16384).arrayBuffer();
          while (target.readyState === "open" && target.bufferedAmount > 512 * 1024) {
            await new Promise((resolve) => setTimeout(resolve, 10));
          }
          if (target !== files || target.readyState !== "open") return;
          target.send(chunk);
          if (Date.now() - shown > 1000) {
            shown = Date.now();
            toast(`Sending ${file.name}: ${Math.round(offset / file.size * 100)}%`);
          }
        }
      }
    } catch {
      toast("That file could not be read. Folders cannot be sent.");
    } finally {
      sending = false;
    }
  }
  stream.addEventListener("dragover", (event) => event.preventDefault());
  stream.addEventListener("drop", (event) => {
    event.preventDefault();
    sendFiles([...event.dataTransfer.files]);
  });
  $("send-file").onclick = () => $("file-input").click();
  $("file-input").onchange = () => {
    sendFiles([...$("file-input").files]);
    $("file-input").value = "";
  };

  // Browsers have no gamepad events, so poll and send only what changed.
  setInterval(() => {
    const pad = [...(navigator.getGamepads?.() || [])].find((item) => item?.mapping === "standard");
    if (!pad || !controlling() || !document.hasFocus()) return;
    const state = {
      buttons: pad.buttons.slice(0, 17).map((button) => Math.round(button.value * 100) / 100),
      // Small dead zone so a resting stick stays quiet.
      axes: pad.axes.slice(0, 4).map((value) => (Math.abs(value) < 0.08 ? 0 : Math.round(value * 1000) / 1000)),
    };
    const text = JSON.stringify(state);
    if (text === lastPad) return;
    lastPad = text;
    send({ event: "pad", ...state });
  }, 8);

  function screenshot() {
    if (!video.videoWidth) return toast("There is no picture yet.");
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext("2d").drawImage(video, 0, 0);
    canvas.toBlob((blob) => {
      const link = document.createElement("a");
      link.href = URL.createObjectURL(blob);
      link.download = `lumen-${new Date().toISOString().replace(/[:.]/g, "-")}.png`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    });
  }

  function togglePanel(open = $("panel").hidden) {
    send({ event: "release" });
    $("panel").hidden = !open;
    if (open) unlockMouse();
    if (open) $("panel-close").focus(); else video.focus();
  }

  async function toggleFullscreen() {
    if (document.fullscreenElement) return document.exitFullscreen();
    await stream.requestFullscreen();
    // Lets system shortcuts such as Alt+Tab reach the remote computer while fullscreen.
    navigator.keyboard?.lock?.().catch(() => {});
  }

  // Position inside the picture itself, ignoring letterbox bars.
  function pictureBox() {
    const box = video.getBoundingClientRect();
    const width = video.videoWidth || box.width;
    const height = video.videoHeight || box.height;
    const fit = $("fit").value;
    const scale = fit === "none" ? 1 : Math[fit === "cover" ? "max" : "min"](box.width / width, box.height / height);
    return { box, width, height, scale };
  }

  function picturePoint(event) {
    const { box, width, height, scale } = pictureBox();
    const x = (event.clientX - box.left - (box.width - width * scale) / 2) / (width * scale);
    const y = (event.clientY - box.top - (box.height - height * scale) / 2) / (height * scale);
    return { x: Math.min(1, Math.max(0, x)), y: Math.min(1, Math.max(0, y)) };
  }

  const BUTTONS = ["left", "middle", "right"];
  let moveFrame = null;
  let pendingMove = null;
  const flushMove = () => {
    cancelAnimationFrame(moveFrame);
    moveFrame = null;
    if (pendingMove) sendInput(pendingMove);
    pendingMove = null;
  };

  let restX = 0;
  let restY = 0;
  video.addEventListener("pointermove", (event) => {
    if (document.pointerLockElement === video) {
      // Send at once: waiting for the next frame would add lag to aiming.
      const sensitivity = Number($("sensitivity").value);
      restX += event.movementX * sensitivity;
      restY += event.movementY * sensitivity;
      const dx = Math.trunc(restX);
      const dy = Math.trunc(restY);
      restX -= dx;
      restY -= dy;
      if (dx || dy) sendInput({ event: "rel", dx, dy });
      return;
    }
    // A captured pointer must never be sent positions: games read the jump as a wild camera swing.
    if (relative()) return;
    pendingMove = { event: "move", ...picturePoint(event) };
    if (!moveFrame) moveFrame = requestAnimationFrame(flushMove);
  });
  // Mouse events, not pointer events: those report only the first button held, so a right click
  // while the left is down (mining, then placing) would be lost.
  const held = new Set();
  video.addEventListener("pointerdown", (event) => {
    if (document.pointerLockElement !== video && !relative()) video.setPointerCapture(event.pointerId);
  });
  video.addEventListener("mousedown", (event) => {
    event.preventDefault();
    video.focus();
    const button = BUTTONS[event.button];
    if (!controlling() || !button) return;
    if (relative() && document.pointerLockElement !== video) {
      lockMouse();
      return;
    }
    if (document.pointerLockElement !== video) pendingMove = { event: "move", ...picturePoint(event) };
    flushMove();
    held.add(button);
    sendInput({ event: "button", button, down: true });
  });
  window.addEventListener("mouseup", (event) => {
    const button = BUTTONS[event.button];
    if (!button || !held.delete(button)) return;
    flushMove();
    send({ event: "button", button, down: false });
  });
  video.addEventListener("contextmenu", (event) => event.preventDefault());

  let wheelX = 0;
  let wheelY = 0;
  video.addEventListener("wheel", (event) => {
    event.preventDefault();
    const unit = event.deltaMode === 0 ? 100 : 3;
    wheelX += event.deltaX / unit;
    wheelY -= event.deltaY / unit;
    const dx = Math.trunc(wheelX);
    const dy = Math.trunc(wheelY);
    if (!dx && !dy) return;
    wheelX -= dx;
    wheelY -= dy;
    sendInput({ event: "wheel", dx, dy });
  }, { passive: false });

  function onKey(event, down) {
    if (stream.hidden) return;
    if (event.ctrlKey && event.shiftKey && ["KeyL", "KeyM", "KeyF", "KeyS"].includes(event.code)) {
      event.preventDefault();
      if (!down || event.repeat) return;
      send({ event: "release" });
      if (event.code === "KeyL") togglePanel();
      if (event.code === "KeyM") unlockMouse();
      if (event.code === "KeyF") toggleFullscreen();
      if (event.code === "KeyS") $("show-stats").click();
      return;
    }
    if (!controlling()) return;
    event.preventDefault();
    sendInput({ event: "key", code: event.code, down });
  }
  document.addEventListener("keydown", (event) => onKey(event, true));
  document.addEventListener("keyup", (event) => onKey(event, false));
  window.addEventListener("blur", () => send({ event: "release" }));

  // The floating button can be dragged out of the way; a plain click opens the menu.
  const fab = $("fab");
  let drag = null;
  fab.addEventListener("pointerdown", (event) => {
    drag = { x: event.clientX - fab.offsetLeft, y: event.clientY - fab.offsetTop, startX: event.clientX, startY: event.clientY, moved: false };
    fab.setPointerCapture(event.pointerId);
  });
  fab.addEventListener("pointermove", (event) => {
    if (!drag) return;
    drag.moved ||= Math.hypot(event.clientX - drag.startX, event.clientY - drag.startY) > 5;
    if (!drag.moved) return;
    fab.style.left = Math.min(innerWidth - 46, Math.max(4, event.clientX - drag.x)) + "px";
    fab.style.top = Math.min(innerHeight - 46, Math.max(4, event.clientY - drag.y)) + "px";
  });
  fab.addEventListener("pointerup", () => { if (drag && !drag.moved) togglePanel(); drag = null; });
  fab.addEventListener("click", (event) => { if (event.detail === 0) togglePanel(); });

  $("screenshot").onclick = screenshot;
  document.addEventListener("pointerlockchange", () => {
    drawCursor();
    if (document.pointerLockElement) return;
    const byUs = releasing;
    releasing = false;
    // Escape frees the mouse without ever reaching the page, so pass it on to the game's menu.
    if (!byUs && hostCaptured) setTimeout(() => {
      if (!document.hasFocus()) return;
      sendInput({ event: "key", code: "Escape", down: true });
      sendInput({ event: "key", code: "Escape", down: false });
    }, 60);
  });
  window.addEventListener("resize", drawCursor);
  document.querySelectorAll("[data-preset]").forEach((button) => {
    button.onclick = () => {
      const [width, fps, bitrate] = button.dataset.preset.split(",");
      for (const [id, value] of [["max-width", width], ["fps", fps], ["bitrate", bitrate]]) {
        $(id).value = value;
        $(id).dispatchEvent(new Event("change"));
      }
      applyView();
      toast(button.textContent + " preset applied.");
    };
  });
  $("panel-close").onclick = () => togglePanel(false);
  $("fullscreen").onclick = () => toggleFullscreen();
  $("disconnect").onclick = () => { send({ event: "release" }); showConnect(); };
  $("cancel-button").onclick = () => showConnect();
  for (const id of ["max-width", "fps", "bitrate"]) {
    $(id).addEventListener("change", () => {
      const key = id === "bitrate" ? "bitrate_kbps" : id.replace("-", "_");
      send({ event: "config", [key]: Number($(id).value) * (id === "bitrate" ? 1000 : 1) });
    });
  }
  const resetAdapted = () => { adapted = null; badSeconds = goodSeconds = 0; };
  $("bitrate").addEventListener("change", resetAdapted);
  $("auto-bitrate").addEventListener("change", () => {
    resetAdapted();
    send({ event: "config", bitrate_kbps: Number($("bitrate").value) * 1000 });
  });
  for (const id of ["fit", "bitrate", "show-stats", "control", "mouse-mode", "sensitivity"]) $(id).addEventListener("input", applyView);
  for (const id of ["audio-on", "volume"]) $(id).addEventListener("input", applySound);
  document.querySelectorAll("[data-combo]").forEach((button) => {
    button.onclick = () => {
      const codes = button.dataset.combo.split(",");
      codes.forEach((code) => send({ event: "key", code, down: true }));
      codes.reverse().forEach((code) => send({ event: "key", code, down: false }));
      togglePanel(false);
    };
  });
  $("clip-send").onclick = async () => {
    try {
      send({ event: "clipboard_set", value: await navigator.clipboard.readText() });
      toast("Sent. Press Ctrl+V on the other computer to paste.");
    } catch { toast("Clipboard access was blocked."); }
  };
  $("clip-get").onclick = () => send({ event: "clipboard_get" });

  $("connect-form").addEventListener("submit", (event) => {
    event.preventDefault();
    pendingCode = $("access-code").value;
    if (!direct() && !hostId()) return showConnect("Enter the Host ID.");
    if (!store.get(tokenKey()) && !pendingCode.trim()) return showConnect("Enter the pairing code shown on the other computer.");
    retries = 0;
    connect();
  });

  async function start() {
    $("host-id").value = query.get("host_id") || "";
    applyView();
    // A page served by a host (rather than a relay or the desktop app) exposes /api/info.
    if (!lan && !relay && location.protocol.startsWith("http")) {
      try {
        const response = await fetch("/api/info", { cache: "no-store" });
        if (response.ok) localInfo = await response.json();
      } catch { /* served by a relay */ }
      if (localInfo) $("host-id").value = localInfo.host_id;
    }
    showConnect();
    $("access-code").value = pendingCode;
    if ((direct() || hostId()) && (store.get(tokenKey()) || pendingCode)) connect();
  }
  start();

  // Retire the old offline cache so updates show up immediately.
  navigator.serviceWorker?.getRegistrations?.().then((list) => list.forEach((item) => item.unregister())).catch(() => {});
})();
