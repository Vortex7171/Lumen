//! Lumen's native video sender. The Python host keeps signalling, sign-in and input handling;
//! this process owns the WebRTC connection and reads the encoder's output directly.
//! It talks to Python in JSON lines over stdin and stdout and exits when stdin closes.

use std::collections::HashMap;
use std::process::Stdio;
use std::sync::Arc;
use std::time::{Duration, Instant};

use base64::{engine::general_purpose::STANDARD as B64, Engine};
use bytes::Bytes;
use serde_json::{json, Value};
use tokio::io::{AsyncBufReadExt, AsyncReadExt, BufReader};
use tokio::process::{Child, Command};
use tokio::sync::{mpsc, Mutex};
use webrtc::api::interceptor_registry::register_default_interceptors;
use webrtc::api::media_engine::{MediaEngine, MIME_TYPE_H264, MIME_TYPE_OPUS};
use webrtc::api::APIBuilder;
use webrtc::data_channel::RTCDataChannel;
use webrtc::ice_transport::ice_server::RTCIceServer;
use webrtc::interceptor::registry::Registry;
use webrtc::media::Sample;
use webrtc::peer_connection::configuration::RTCConfiguration;
use webrtc::peer_connection::sdp::session_description::RTCSessionDescription;
use webrtc::peer_connection::RTCPeerConnection;
use webrtc::rtp_transceiver::rtp_codec::RTCRtpCodecCapability;
use webrtc::track::track_local::track_local_static_sample::TrackLocalStaticSample;
use webrtc::track::track_local::TrackLocal;

type Events = mpsc::UnboundedSender<Value>;
type Channels = Arc<Mutex<HashMap<String, Arc<RTCDataChannel>>>>;
const START_CODE: [u8; 4] = [0, 0, 0, 1];

/// Turns FLV video tags into Annex B access units. FLV gives each frame's length up front,
/// so a frame can be sent the moment it is encoded instead of when the next one starts.
#[derive(Default)]
struct Flv {
    parameter_sets: Vec<u8>,
    length_size: usize,
}

impl Flv {
    fn tag(&mut self, data: &[u8]) -> Option<Vec<u8>> {
        if data.len() < 5 || data[0] & 0x0F != 7 {
            return None;
        }
        if data[1] == 0 {
            self.configure(&data[5..]);
            return None;
        }
        if data[1] != 1 || self.length_size == 0 {
            return None;
        }
        let mut out = if data[0] >> 4 == 1 { self.parameter_sets.clone() } else { Vec::new() };
        let mut index = 5;
        while index + self.length_size <= data.len() {
            let size = data[index..index + self.length_size].iter().fold(0usize, |n, b| n << 8 | *b as usize);
            index += self.length_size;
            let end = index.saturating_add(size).min(data.len());
            out.extend_from_slice(&START_CODE);
            out.extend_from_slice(&data[index..end]);
            index = end;
        }
        (!out.is_empty()).then_some(out)
    }

    fn configure(&mut self, record: &[u8]) {
        if record.len() < 6 {
            return;
        }
        self.length_size = (record[4] & 3) as usize + 1;
        let mut out = Vec::new();
        let mut index = 5;
        for mask in [0x1Fu8, 0xFF] {
            let Some(count) = record.get(index).map(|b| b & mask) else { break };
            index += 1;
            for _ in 0..count {
                let Some(length) = record.get(index..index + 2) else { return };
                let size = (length[0] as usize) << 8 | length[1] as usize;
                index += 2;
                let Some(set) = record.get(index..index + size) else { return };
                out.extend_from_slice(&START_CODE);
                out.extend_from_slice(set);
                index += size;
            }
        }
        self.parameter_sets = out;
    }
}

/// Run one encoder until it is replaced or ends.
async fn pump(mut child: Child, track: Arc<TrackLocalStaticSample>, nominal: Duration, events: Events, id: u64) {
    let Some(mut out) = child.stdout.take() else { return };
    let mut flv = Flv::default();
    let mut header = [0u8; 13];
    let mut last = Instant::now();
    if out.read_exact(&mut header).await.is_ok() {
        loop {
            let mut head = [0u8; 11];
            if out.read_exact(&mut head).await.is_err() {
                break;
            }
            let size = (head[1] as usize) << 16 | (head[2] as usize) << 8 | head[3] as usize;
            let mut body = vec![0u8; size + 4];
            if out.read_exact(&mut body).await.is_err() {
                break;
            }
            if head[0] != 9 {
                continue;
            }
            if let Some(unit) = flv.tag(&body[..size]) {
                // The duration drives RTP timestamps, so follow the real time between frames.
                let duration = last.elapsed().clamp(Duration::from_millis(1), nominal * 8);
                last = Instant::now();
                let sample = Sample { data: Bytes::from(unit), duration, ..Default::default() };
                if track.write_sample(&sample).await.is_err() {
                    break;
                }
            }
        }
    }
    let _ = events.send(json!({"event": "video_ended", "id": id}));
}

async fn watch_channel(channel: Arc<RTCDataChannel>, events: Events) {
    let label = channel.label().to_owned();
    let (name, tx) = (label.clone(), events.clone());
    channel.on_open(Box::new(move || {
        let _ = tx.send(json!({"event": "open", "channel": name}));
        Box::pin(async {})
    }));
    let (name, tx) = (label.clone(), events.clone());
    channel.on_close(Box::new(move || {
        let _ = tx.send(json!({"event": "close", "channel": name}));
        Box::pin(async {})
    }));
    channel.on_message(Box::new(move |message| {
        let event = if message.is_string {
            json!({"event": "message", "channel": label, "text": String::from_utf8_lossy(&message.data)})
        } else {
            json!({"event": "message", "channel": label, "data": B64.encode(&message.data)})
        };
        let _ = events.send(event);
        Box::pin(async {})
    }));
}

struct Session {
    pc: Arc<RTCPeerConnection>,
    video: Arc<TrackLocalStaticSample>,
    audio: Option<Arc<TrackLocalStaticSample>>,
    channels: Channels,
}

async fn start(command: &Value, events: Events) -> webrtc::error::Result<Session> {
    let mut media = MediaEngine::default();
    media.register_default_codecs()?;
    // The default interceptors resend lost packets on request and report statistics.
    let registry = register_default_interceptors(Registry::new(), &mut media)?;
    let api = APIBuilder::new().with_media_engine(media).with_interceptor_registry(registry).build();

    let ice_servers = command["ice_servers"]
        .as_array()
        .into_iter()
        .flatten()
        .map(|server| {
            let urls = match &server["urls"] {
                Value::String(one) => vec![one.clone()],
                many => many.as_array().into_iter().flatten().filter_map(|u| u.as_str().map(str::to_owned)).collect(),
            };
            RTCIceServer {
                urls,
                username: server["username"].as_str().unwrap_or_default().to_owned(),
                credential: server["credential"].as_str().unwrap_or_default().to_owned(),
                ..Default::default()
            }
        })
        .collect();
    let pc = Arc::new(api.new_peer_connection(RTCConfiguration { ice_servers, ..Default::default() }).await?);

    let video = Arc::new(TrackLocalStaticSample::new(
        RTCRtpCodecCapability { mime_type: MIME_TYPE_H264.to_owned(), ..Default::default() },
        "video".to_owned(),
        "lumen".to_owned(),
    ));
    let mut senders = vec![pc.add_track(Arc::clone(&video) as Arc<dyn TrackLocal + Send + Sync>).await?];
    let mut audio = None;
    if command["audio"].as_bool().unwrap_or(false) {
        let track = Arc::new(TrackLocalStaticSample::new(
            RTCRtpCodecCapability { mime_type: MIME_TYPE_OPUS.to_owned(), ..Default::default() },
            "audio".to_owned(),
            "lumen".to_owned(),
        ));
        senders.push(pc.add_track(Arc::clone(&track) as Arc<dyn TrackLocal + Send + Sync>).await?);
        audio = Some(track);
    }
    // Feedback must be read for the interceptors to act on it.
    for sender in senders {
        tokio::spawn(async move { while sender.read_rtcp().await.is_ok() {} });
    }

    let channels: Channels = Arc::default();
    for label in command["channels"].as_array().into_iter().flatten().filter_map(Value::as_str) {
        let channel = pc.create_data_channel(label, None).await?;
        watch_channel(Arc::clone(&channel), events.clone()).await;
        channels.lock().await.insert(label.to_owned(), channel);
    }

    let tx = events.clone();
    pc.on_peer_connection_state_change(Box::new(move |state| {
        let _ = tx.send(json!({"event": "state", "state": state.to_string()}));
        Box::pin(async {})
    }));

    let offer = pc.create_offer(None).await?;
    let mut gathered = pc.gathering_complete_promise().await;
    pc.set_local_description(offer).await?;
    // An unreachable STUN server must not hold the session up.
    let _ = tokio::time::timeout(Duration::from_secs(3), gathered.recv()).await;
    if let Some(local) = pc.local_description().await {
        let _ = events.send(json!({"event": "offer", "sdp": local.sdp}));
    }
    Ok(Session { pc, video, audio, channels })
}

#[tokio::main]
async fn main() {
    let (events, mut outgoing) = mpsc::unbounded_channel::<Value>();
    let writer = tokio::task::spawn_blocking(move || {
        use std::io::Write;
        while let Some(event) = outgoing.blocking_recv() {
            let mut out = std::io::stdout().lock();
            if writeln!(out, "{event}").and_then(|_| out.flush()).is_err() {
                break;
            }
        }
    });

    let mut lines = BufReader::new(tokio::io::stdin()).lines();
    let mut session: Option<Session> = None;
    let mut encoder: Option<tokio::task::JoinHandle<()>> = None;
    while let Ok(Some(line)) = lines.next_line().await {
        let Ok(command) = serde_json::from_str::<Value>(&line) else { continue };
        match command["cmd"].as_str().unwrap_or_default() {
            "start" => match start(&command, events.clone()).await {
                Ok(started) => session = Some(started),
                Err(error) => {
                    let _ = events.send(json!({"event": "error", "message": error.to_string()}));
                }
            },
            "video" => {
                let Some(current) = &session else { continue };
                // Dropping the task drops the old FFmpeg, which is set to die with it.
                if let Some(old) = encoder.take() {
                    old.abort();
                    let _ = old.await;
                }
                let args: Vec<&str> = command["argv"].as_array().into_iter().flatten().filter_map(Value::as_str).collect();
                let Some((program, rest)) = args.split_first() else { continue };
                let mut process = Command::new(program);
                process.args(rest).stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::null()).kill_on_drop(true);
                #[cfg(windows)]
                process.creation_flags(0x0800_0000); // no console window
                let id = command["id"].as_u64().unwrap_or(0);
                match process.spawn() {
                    Ok(child) => {
                        let nominal = Duration::from_secs(1) / command["fps"].as_u64().unwrap_or(60).max(1) as u32;
                        encoder = Some(tokio::spawn(pump(child, Arc::clone(&current.video), nominal, events.clone(), id)));
                    }
                    Err(_) => {
                        let _ = events.send(json!({"event": "video_ended", "id": id}));
                    }
                }
            }
            "answer" => {
                let Some(current) = &session else { continue };
                let sdp = command["sdp"].as_str().unwrap_or_default().to_owned();
                let result = match RTCSessionDescription::answer(sdp) {
                    Ok(answer) => current.pc.set_remote_description(answer).await,
                    Err(error) => Err(error),
                };
                if let Err(error) = result {
                    let _ = events.send(json!({"event": "error", "message": error.to_string()}));
                }
            }
            "send" => {
                let Some(current) = &session else { continue };
                let channel = current.channels.lock().await.get(command["channel"].as_str().unwrap_or_default()).cloned();
                if let Some(channel) = channel {
                    let _ = channel.send_text(command["text"].as_str().unwrap_or_default().to_owned()).await;
                }
            }
            "audio" => {
                if let Some(track) = session.as_ref().and_then(|s| s.audio.as_ref()) {
                    if let Ok(data) = B64.decode(command["data"].as_str().unwrap_or_default()) {
                        let sample = Sample { data: Bytes::from(data), duration: Duration::from_millis(20), ..Default::default() };
                        let _ = track.write_sample(&sample).await;
                    }
                }
            }
            "close" => break,
            _ => {}
        }
    }
    if let Some(task) = encoder.take() {
        task.abort();
        let _ = task.await;
    }
    if let Some(current) = session.take() {
        let _ = tokio::time::timeout(Duration::from_secs(2), current.pc.close()).await;
    }
    drop(events);
    let _ = tokio::time::timeout(Duration::from_secs(1), writer).await;
    std::process::exit(0);
}
