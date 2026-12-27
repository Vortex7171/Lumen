from __future__ import annotations

import json
import os
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

from PySide6.QtCore import QSettings, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import __version__
from .capture import media_capabilities
from .config import DEFAULT_HOST_PORT, HostConfig, user_config_dir
from .host import _lan_addresses, create_host_app


@dataclass(frozen=True)
class SavedDevice:
    device_id: str
    name: str
    address: str
    host_id: str = ""


class DeviceStore:
    """Small local device library. Pairing tokens stay in the private WebEngine profile."""

    def __init__(self) -> None:
        self.path = user_config_dir() / "devices.json"

    def list(self) -> list[SavedDevice]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Could not read the Lumen device library: {exc}") from exc
        devices = data.get("devices", []) if isinstance(data, dict) else []
        result: list[SavedDevice] = []
        for item in devices:
            if not isinstance(item, dict):
                continue
            try:
                result.append(
                    SavedDevice(
                        device_id=str(item["device_id"]),
                        name=str(item["name"]),
                        address=str(item["address"]),
                        host_id=str(item.get("host_id", "")),
                    )
                )
            except KeyError:
                continue
        return result

    def save(self, devices: list[SavedDevice]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 1,
            "devices": [
                {
                    "device_id": item.device_id,
                    "name": item.name,
                    "address": item.address,
                    "host_id": item.host_id,
                }
                for item in devices
            ],
        }
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        try:
            os.chmod(temporary, 0o600)
        except OSError:
            pass
        os.replace(temporary, self.path)
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    def add(self, name: str, address: str, host_id: str = "") -> SavedDevice:
        name = name.strip()[:64]
        address = address.strip().rstrip("/")
        host_id = host_id.strip().lower()
        parsed = urlsplit(address)
        if not name:
            raise ValueError("Give this computer a name.")
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("Enter a full host or relay address beginning with http:// or https://.")
        if parsed.username or parsed.password:
            raise ValueError("Do not put usernames or passwords in the connection address.")
        if host_id and (not 6 <= len(host_id) <= 20 or not host_id.isalnum()):
            raise ValueError("The host ID must be 6–20 letters or numbers.")
        devices = self.list()
        duplicate = next(
            (item for item in devices if item.address == address and item.host_id == host_id),
            None,
        )
        if duplicate:
            updated = SavedDevice(duplicate.device_id, name, address, host_id)
            self.save([updated if item.device_id == duplicate.device_id else item for item in devices])
            return updated
        import secrets

        device = SavedDevice(secrets.token_hex(8), name, address, host_id)
        self.save([*devices, device])
        return device

    def remove(self, device_id: str) -> None:
        self.save([item for item in self.list() if item.device_id != device_id])


class AddDeviceDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add a computer")
        self.setMinimumWidth(440)
        layout = QVBoxLayout(self)
        title = QLabel("Connect to a computer")
        title.setObjectName("dialogTitle")
        subtitle = QLabel("Use the host's LAN address, or your relay's HTTPS address.")
        subtitle.setObjectName("muted")
        layout.addWidget(title)
        layout.addWidget(subtitle)

        form = QFormLayout()
        self.name = QLineEdit()
        self.name.setPlaceholderText("e.g. Gaming PC")
        self.address = QLineEdit()
        self.address.setPlaceholderText("http://192.168.1.20:47821")
        self.host_id = QLineEdit()
        self.host_id.setPlaceholderText("Only needed when connecting through a relay")
        form.addRow("Computer name", self.name)
        form.addRow("Host / relay address", self.address)
        form.addRow("Host ID", self.host_id)
        layout.addLayout(form)

        note = QLabel("The pairing code is entered once on the connection screen. After pairing, this app remembers the device.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        layout.addWidget(note)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Save)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def values(self) -> tuple[str, str, str]:
        return self.name.text(), self.address.text(), self.host_id.text()


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"Lumen {__version__}")
        icon_path = Path(__file__).resolve().parent / "static" / "lumen-mark.svg"
        if icon_path.is_file():
            self.setWindowIcon(QIcon(str(icon_path)))
        self.resize(1240, 820)
        self.setMinimumSize(980, 660)
        self.store = DeviceStore()
        self.settings = QSettings("Lumen", "Lumen")
        self.host_server = None
        self.host_thread: threading.Thread | None = None
        self.host_config: HostConfig | None = None
        self.host_runtime = None

        self._build_ui()
        self._apply_style()
        self.refresh_devices()
        self.refresh_host_status()

        self.poll_timer = QTimer(self)
        self.poll_timer.timeout.connect(self.refresh_host_status)
        self.poll_timer.start(2500)

    def _build_ui(self) -> None:
        root = QWidget()
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(222)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(18, 24, 18, 18)
        side_layout.setSpacing(10)

        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(4, 0, 0, 0)
        brand_icon = QLabel()
        icon_path = Path(__file__).resolve().parent / "static" / "lumen-mark.svg"
        if icon_path.is_file():
            brand_icon.setPixmap(QIcon(str(icon_path)).pixmap(30, 30))
        brand_row.addWidget(brand_icon)
        brand = QLabel("Lumen")
        brand.setObjectName("brand")
        brand_row.addWidget(brand)
        brand_row.addStretch(1)
        side_layout.addLayout(brand_row)
        tagline = QLabel("REMOTE DESKTOP")
        tagline.setObjectName("tagline")
        side_layout.addWidget(tagline)
        side_layout.addSpacing(30)

        self.stack = QStackedWidget()
        self.nav_buttons: list[QPushButton] = []
        for label, index in (("⌂   Home", 0), ("▦   Devices", 1), ("▣   Host this PC", 2), ("⚙   Settings", 3)):
            button = QPushButton(label)
            button.setObjectName("navButton")
            button.setCheckable(True)
            button.clicked.connect(lambda checked=False, page=index: self.show_page(page))
            side_layout.addWidget(button)
            self.nav_buttons.append(button)
        self.nav_buttons[0].setChecked(True)

        side_layout.addStretch(1)
        side_status = QLabel("LOCAL-FIRST · ENCRYPTED STREAM")
        side_status.setObjectName("sideStatus")
        side_layout.addWidget(side_status)

        self.overview_page = self._build_overview_page()
        self.devices_page = self._build_devices_page()
        self.host_page = self._build_host_page()
        self.settings_page = self._build_settings_page()
        self.session_page = self._build_session_page()
        self.stack.addWidget(self.overview_page)
        self.stack.addWidget(self.devices_page)
        self.stack.addWidget(self.host_page)
        self.stack.addWidget(self.settings_page)
        self.stack.addWidget(self.session_page)

        root_layout.addWidget(sidebar)
        root_layout.addWidget(self.stack, 1)
        self.setCentralWidget(root)

        exit_action = QAction("Quit Lumen", self)
        exit_action.triggered.connect(self.close)
        self.addAction(exit_action)

    def _build_overview_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(34, 30, 34, 30)
        layout.setSpacing(20)

        eyebrow = QLabel("YOUR REMOTE DESKTOP")
        eyebrow.setObjectName("sectionLabel")
        title = QLabel("Welcome to Lumen")
        title.setObjectName("pageTitle")
        subtitle = QLabel("Your computers, ready when you need them.")
        subtitle.setObjectName("muted")
        layout.addWidget(eyebrow)
        layout.addWidget(title)
        layout.addWidget(subtitle)

        cards = QHBoxLayout()
        cards.setSpacing(14)
        for heading, value_name, detail in (
            ("SAVED DEVICES", "overview_device_count", "Computers in your library"),
            ("HOST STATUS", "overview_host_state", "Share this computer securely"),
            ("RECENT DEVICE", "overview_recent", "The last computer you opened"),
        ):
            card = QFrame()
            card.setObjectName("overviewCard")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(18, 18, 18, 18)
            card_layout.setSpacing(9)
            heading_label = QLabel(heading)
            heading_label.setObjectName("sectionLabel")
            value = QLabel("—")
            value.setObjectName("overviewValue")
            value.setWordWrap(True)
            setattr(self, value_name, value)
            detail_label = QLabel(detail)
            detail_label.setObjectName("muted")
            detail_label.setWordWrap(True)
            card_layout.addWidget(heading_label)
            card_layout.addWidget(value)
            card_layout.addWidget(detail_label)
            cards.addWidget(card, 1)
        layout.addLayout(cards)

        actions = QFrame()
        actions.setObjectName("card")
        action_layout = QVBoxLayout(actions)
        action_layout.setContentsMargins(22, 20, 22, 20)
        action_layout.setSpacing(12)
        action_title = QLabel("Get connected")
        action_title.setObjectName("cardTitle")
        action_text = QLabel("Add a computer using its LAN address or the HTTPS address of your own Lumen relay. Pair it once, then reconnect with its saved device token.")
        action_text.setObjectName("muted")
        action_text.setWordWrap(True)
        action_buttons = QHBoxLayout()
        add_device = QPushButton("＋  Add computer")
        add_device.setObjectName("primaryButton")
        add_device.clicked.connect(self.add_device)
        view_devices = QPushButton("View devices")
        view_devices.clicked.connect(lambda: self.show_page(1))
        host_this_pc = QPushButton("Host this PC")
        host_this_pc.clicked.connect(lambda: self.show_page(2))
        action_buttons.addWidget(add_device)
        action_buttons.addWidget(view_devices)
        action_buttons.addWidget(host_this_pc)
        action_buttons.addStretch(1)
        action_layout.addWidget(action_title)
        action_layout.addWidget(action_text)
        action_layout.addLayout(action_buttons)
        layout.addWidget(actions)
        layout.addStretch(1)
        return page

    def _refresh_overview(self) -> None:
        if not hasattr(self, "overview_device_count"):
            return
        try:
            devices = self.store.list()
            self.overview_device_count.setText(str(len(devices)))
        except RuntimeError:
            self.overview_device_count.setText("Unavailable")
        host_running = self.host_config is not None
        self.overview_host_state.setText("Running" if host_running else "Stopped")
        recent_name = str(self.settings.value("last_device_name", "")).strip()
        self.overview_recent.setText(recent_name or "No recent connection")

    def _build_devices_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(34, 28, 34, 28)
        layout.setSpacing(18)

        top = QHBoxLayout()
        heading = QVBoxLayout()
        title = QLabel("Your computers")
        title.setObjectName("pageTitle")
        subtitle = QLabel("Connect to a saved computer, on your network or through your relay.")
        subtitle.setObjectName("muted")
        heading.addWidget(title)
        heading.addWidget(subtitle)
        top.addLayout(heading, 1)
        add = QPushButton("+  Add computer")
        add.setObjectName("primaryButton")
        add.clicked.connect(self.add_device)
        top.addWidget(add, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(top)

        self.device_count = QLabel("SAVED COMPUTERS")
        self.device_count.setObjectName("sectionLabel")
        layout.addWidget(self.device_count)

        self.device_scroll = QScrollArea()
        self.device_scroll.setWidgetResizable(True)
        self.device_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.device_container = QWidget()
        self.device_layout = QVBoxLayout(self.device_container)
        self.device_layout.setContentsMargins(0, 0, 8, 0)
        self.device_layout.setSpacing(12)
        self.device_layout.addStretch(1)
        self.device_scroll.setWidget(self.device_container)
        layout.addWidget(self.device_scroll, 1)

        hint = QLabel("Tip: add a host's local address for the fastest connection. For internet access, use the HTTPS address of your own relay.")
        hint.setObjectName("bottomHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        return page

    def _build_host_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(34, 28, 34, 28)
        layout.setSpacing(18)

        title = QLabel("This computer")
        title.setObjectName("pageTitle")
        subtitle = QLabel("Copy the Host ID and pairing code for relay connections, or share the LAN address for a direct connection.")
        subtitle.setObjectName("muted")
        layout.addWidget(title)
        layout.addWidget(subtitle)

        card = QFrame()
        card.setObjectName("card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(22, 20, 22, 20)
        card_layout.setSpacing(12)
        self.host_status = QLabel("Hosting is off")
        self.host_status.setObjectName("cardTitle")
        self.host_urls = QLabel("Enable hosting in Settings to share this computer.")
        self.host_urls.setObjectName("muted")
        self.host_urls.setWordWrap(True)
        id_row = QHBoxLayout()
        self.host_id_label = QLabel("Host ID: —")
        self.host_id_label.setObjectName("hostId")
        copy_id = QPushButton("Copy Host ID")
        copy_id.clicked.connect(self.copy_host_id)
        id_row.addWidget(self.host_id_label, 1)
        id_row.addWidget(copy_id)

        row = QHBoxLayout()
        self.pairing_code = QLabel("— — — — — — — — — — — —")
        self.pairing_code.setObjectName("pairingCode")
        copy = QPushButton("Copy code")
        copy.clicked.connect(self.copy_pairing_code)
        row.addWidget(self.pairing_code, 1)
        row.addWidget(copy)
        card_layout.addWidget(self.host_status)
        card_layout.addWidget(self.host_urls)
        card_layout.addLayout(id_row)
        card_layout.addLayout(row)
        layout.addWidget(card)

        devices_title = QLabel("TRUSTED DEVICES")
        devices_title.setObjectName("sectionLabel")
        layout.addWidget(devices_title)
        self.trusted_layout = QVBoxLayout()
        self.trusted_layout.setSpacing(8)
        trusted_frame = QFrame()
        trusted_frame.setObjectName("card")
        trusted_frame.setLayout(self.trusted_layout)
        layout.addWidget(trusted_frame)
        layout.addStretch(1)
        return page

    def _build_settings_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(34, 28, 34, 28)
        layout.setSpacing(18)
        title = QLabel("Settings")
        title.setObjectName("pageTitle")
        subtitle = QLabel("Choose how this computer can be reached.")
        subtitle.setObjectName("muted")
        layout.addWidget(title)
        layout.addWidget(subtitle)

        card = QFrame()
        card.setObjectName("card")
        form = QVBoxLayout(card)
        form.setContentsMargins(22, 20, 22, 20)
        form.setSpacing(14)

        self.host_enabled = QCheckBox("Allow this computer to host connections")
        self.host_enabled.setObjectName("largeCheck")
        self.host_enabled.setChecked(False)
        form.addWidget(self.host_enabled)
        host_note = QLabel("When enabled, Lumen runs a local host in the background while this app is open.")
        host_note.setObjectName("muted")
        host_note.setWordWrap(True)
        form.addWidget(host_note)

        relay_form = QFormLayout()
        self.relay_url = QLineEdit(str(self.settings.value("relay_url", "")))
        self.relay_url.setPlaceholderText("https://relay.your-domain.example")
        self.port = QSpinBox()
        self.port.setRange(1024, 65535)
        self.port.setValue(int(self.settings.value("host_port", DEFAULT_HOST_PORT)))
        relay_form.addRow("Host port", self.port)
        relay_form.addRow("Rendezvous relay URL", self.relay_url)
        form.addLayout(relay_form)

        self.allow_input = QCheckBox("Allow remote keyboard and mouse input")
        self.allow_input.setChecked(bool(self.settings.value("allow_input", False, type=bool)))
        form.addWidget(self.allow_input)

        stream_section = QLabel("STREAMING")
        stream_section.setObjectName("sectionLabel")
        form.addWidget(stream_section)

        self.audio_enabled = QCheckBox("Stream system audio")
        self.audio_enabled.setChecked(bool(self.settings.value("capture_audio", True, type=bool)))
        form.addWidget(self.audio_enabled)

        encoder_form = QFormLayout()
        self.video_encoder = QComboBox()
        for label, key in (
            ("Automatic (recommended)", "auto"),
            ("NVIDIA NVENC", "nvenc"),
            ("Intel Quick Sync", "qsv"),
            ("AMD AMF", "amf"),
            ("VAAPI (Linux)", "vaapi"),
            ("VideoToolbox (macOS)", "videotoolbox"),
            ("Software (CPU)", "software"),
        ):
            self.video_encoder.addItem(label, key)
        saved_encoder = str(self.settings.value("video_encoder", "auto"))
        saved_index = self.video_encoder.findData(saved_encoder)
        self.video_encoder.setCurrentIndex(max(0, saved_index))
        encoder_form.addRow("Video encoder", self.video_encoder)
        form.addLayout(encoder_form)

        media_check_row = QHBoxLayout()
        self.media_check_button = QPushButton("Check media support")
        self.media_check_button.clicked.connect(self.check_media_support)
        media_check_row.addWidget(self.media_check_button)
        self.media_check_status = QLabel("Check this computer's FFmpeg encoders and audio output.")
        self.media_check_status.setObjectName("muted")
        self.media_check_status.setWordWrap(True)
        media_check_row.addWidget(self.media_check_status, 1)
        form.addLayout(media_check_row)

        streaming_note = QLabel("Automatic mode tests available hardware encoders and falls back safely. System audio captures the current speaker output, not the microphone. The selected encoder is used when hosting.")
        streaming_note.setObjectName("muted")
        streaming_note.setWordWrap(True)
        form.addWidget(streaming_note)
        warning = QLabel("Remote input is off by default. Only enable it for people you trust. Your host pairing code is required for a new device; paired devices receive their own revocable token.")
        warning.setObjectName("muted")
        warning.setWordWrap(True)
        form.addWidget(warning)

        self.settings_status = QLabel("Changes are saved automatically when you enable or disable hosting.")
        self.settings_status.setObjectName("muted")
        form.addWidget(self.settings_status)
        layout.addWidget(card)
        layout.addStretch(1)

        relay_note = QLabel("Internet streaming uses a TURN media relay when configured. The rendezvous relay handles pairing and connection setup; media remains end-to-end encrypted.")
        relay_note.setObjectName("muted")
        relay_note.setWordWrap(True)
        form.addWidget(relay_note)

        self.host_enabled.toggled.connect(self.toggle_host)
        self.port.valueChanged.connect(lambda *_: self._save_preferences())
        self.relay_url.editingFinished.connect(self._save_preferences)
        self.allow_input.toggled.connect(self._save_preferences)
        self.audio_enabled.toggled.connect(self._save_preferences)
        self.video_encoder.currentIndexChanged.connect(lambda *_: self._save_preferences())
        return page

    def _build_session_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(16, 14, 16, 16)
        layout.setSpacing(10)
        top = QHBoxLayout()
        back = QPushButton("←  Computers")
        back.clicked.connect(lambda: self.show_page(1))
        self.session_title = QLabel("Remote session")
        self.session_title.setObjectName("sessionTitle")
        top.addWidget(back)
        top.addWidget(self.session_title, 1)
        layout.addLayout(top)
        self.web_view = QWebEngineView()
        profile_dir = user_config_dir() / "web-profile"
        profile_dir.mkdir(parents=True, exist_ok=True)
        self.web_profile = QWebEngineProfile("Lumen", self)
        self.web_profile.setPersistentStoragePath(str(profile_dir))
        self.web_profile.setCachePath(str(profile_dir / "cache"))
        self.web_page = QWebEnginePage(self.web_profile, self.web_view)
        self.web_view.setPage(self.web_page)
        layout.addWidget(self.web_view, 1)
        return page

    def _apply_style(self) -> None:
        self.setStyleSheet("""
            QWidget {
                background: #0b111c;
                color: #e9eef8;
                font-family: "Inter", "Segoe UI", sans-serif;
                font-size: 13px;
            }
            QMainWindow { background: #0b111c; }
            #sidebar {
                background: #0e1725;
                border-right: 1px solid #202d40;
            }
            #brand { color: #f5f7ff; font-size: 25px; font-weight: 800; letter-spacing: -0.8px; padding-left: 2px; }
            #overviewCard { background: #121e2e; border: 1px solid #273851; border-radius: 15px; }
            #overviewValue { color: #f4f6ff; font-size: 25px; font-weight: 800; letter-spacing: -0.7px; }
            #tagline, #sectionLabel {
                color: #7789a5;
                font-size: 10px;
                font-weight: 800;
                letter-spacing: 1.7px;
            }
            #sectionLabel { padding-top: 6px; }
            #sideStatus { color: #63738d; font-size: 9px; font-weight: 700; letter-spacing: 1px; }
            #navButton {
                text-align: left;
                color: #aab8cd;
                background: transparent;
                border: 1px solid transparent;
                border-radius: 10px;
                padding: 13px 12px;
                font-weight: 650;
            }
            #navButton:hover { background: #17243a; color: #f4f6ff; }
            #navButton:checked {
                background: #202f4b;
                border-color: #34486c;
                color: #c9d2ff;
            }
            #pageTitle { color: #f5f7ff; font-size: 31px; font-weight: 800; letter-spacing: -1.1px; }
            #muted { color: #91a1b8; }
            #card {
                background: #121e2e;
                border: 1px solid #273851;
                border-radius: 16px;
            }
            #cardTitle { color: #f0f4ff; font-size: 17px; font-weight: 750; }
            #pairingCode {
                font-family: "Cascadia Code", "Consolas", monospace;
                font-size: 22px;
                font-weight: 800;
                letter-spacing: 2.5px;
                color: #c7d0ff;
            }
            #hostId {
                font-family: "Cascadia Code", "Consolas", monospace;
                font-size: 14px;
                font-weight: 700;
                color: #c7d0ff;
            }
            #bottomHint { color: #8292aa; font-size: 11px; padding: 8px 2px; }
            #sessionTitle { color: #f3f6ff; font-size: 16px; font-weight: 750; }
            QPushButton {
                background: #1b2a40;
                border: 1px solid #344964;
                border-radius: 9px;
                padding: 10px 15px;
                color: #e8effb;
                font-weight: 650;
            }
            QPushButton:hover { background: #263a57; border-color: #4a6388; }
            QPushButton:pressed { background: #172337; }
            QPushButton:disabled { color: #63728b; background: #131d2b; border-color: #202d40; }
            #primaryButton {
                background: #aab8ff;
                border: 1px solid #aab8ff;
                color: #111a31;
                font-weight: 800;
                padding: 11px 17px;
            }
            #primaryButton:hover { background: #c1caff; border-color: #c1caff; }
            QLineEdit, QSpinBox, QComboBox {
                background: #0b1421;
                border: 1px solid #30435f;
                border-radius: 9px;
                padding: 10px 11px;
                color: #edf2fb;
                selection-background-color: #677cda;
                min-height: 20px;
            }
            QLineEdit:focus, QSpinBox:focus, QComboBox:focus { border-color: #9aaaff; }
            QComboBox::drop-down {
                border: 0;
                width: 28px;
                background: transparent;
            }
            QComboBox QAbstractItemView {
                background: #142238;
                color: #edf2fb;
                border: 1px solid #3b506e;
                selection-background-color: #354a76;
                outline: 0;
                padding: 5px;
            }
            QCheckBox { spacing: 10px; color: #dce5f4; font-weight: 600; }
            QCheckBox::indicator {
                width: 18px;
                height: 18px;
                border: 1px solid #50627d;
                border-radius: 5px;
                background: #0b1421;
            }
            QCheckBox::indicator:hover { border-color: #aab8ff; }
            QCheckBox::indicator:checked { background: #aab8ff; border-color: #aab8ff; }
            #largeCheck { color: #f1f4ff; font-size: 15px; font-weight: 800; }
            QScrollArea { background: transparent; border: 0; }
            QScrollBar:vertical { background: #111b2a; width: 9px; margin: 3px; border-radius: 4px; }
            QScrollBar::handle:vertical { background: #3a4b67; border-radius: 4px; min-height: 26px; }
            QScrollBar::handle:vertical:hover { background: #566b8d; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
            QStatusBar {
                color: #91a1b8;
                background: #0e1725;
                border-top: 1px solid #202d40;
            }
            QLabel#dialogTitle { color: #f4f6ff; font-size: 21px; font-weight: 800; }
            QDialog { background: #0e1725; }
        """)

    def show_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        for i, button in enumerate(self.nav_buttons):
            button.setChecked(i == index)
        if index == 0:
            self.refresh_devices()
            self._refresh_overview()
        elif index == 1:
            self.refresh_devices()
        elif index == 2:
            self.refresh_host_status()
        elif index == 3:
            self.settings_status.setText("Settings are saved automatically. Restart hosting to apply host-side changes.")

    def add_device(self) -> None:
        dialog = AddDeviceDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            name, address, host_id = dialog.values()
            self.store.add(name, address, host_id)
        except (ValueError, RuntimeError) as exc:
            QMessageBox.warning(self, "Could not add computer", str(exc))
            return
        self.refresh_devices()

    def refresh_devices(self) -> None:
        self._refresh_overview()
        while self.device_layout.count():
            item = self.device_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
        try:
            devices = self.store.list()
        except RuntimeError as exc:
            self.device_layout.addWidget(QLabel(str(exc)))
            return
        self.device_count.setText(f"SAVED COMPUTERS  ·  {len(devices)}")
        if not devices:
            empty = QFrame()
            empty.setObjectName("card")
            empty_layout = QVBoxLayout(empty)
            empty_layout.setContentsMargins(24, 24, 24, 24)
            title = QLabel("No computers saved yet")
            title.setObjectName("cardTitle")
            description = QLabel("Add a computer using its local address or your relay address. Pair it once and Lumen will remember this device.")
            description.setObjectName("muted")
            description.setWordWrap(True)
            empty_layout.addWidget(title)
            empty_layout.addWidget(description)
            self.device_layout.addWidget(empty)
        for device in devices:
            card = QFrame()
            card.setObjectName("card")
            row = QHBoxLayout(card)
            row.setContentsMargins(17, 14, 17, 14)
            details = QVBoxLayout()
            title = QLabel(device.name)
            title.setObjectName("cardTitle")
            meta = QLabel(device.address + (f"   ·   Host {device.host_id}" if device.host_id else "   ·   Direct host"))
            meta.setObjectName("muted")
            meta.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            details.addWidget(title)
            details.addWidget(meta)
            row.addLayout(details, 1)
            connect = QPushButton("Connect")
            connect.setObjectName("primaryButton")
            connect.clicked.connect(lambda checked=False, item=device: self.connect_device(item))
            remove = QPushButton("Remove")
            remove.clicked.connect(lambda checked=False, key=device.device_id: self.remove_device(key))
            row.addWidget(connect)
            row.addWidget(remove)
            self.device_layout.addWidget(card)
        self.device_layout.addStretch(1)

    def remove_device(self, device_id: str) -> None:
        self.store.remove(device_id)
        self.refresh_devices()

    def connect_device(self, device: SavedDevice) -> None:
        parts = urlsplit(device.address)
        query = parse_qs(parts.query)
        if device.host_id:
            query["host_id"] = [device.host_id]
        url = urlunsplit((parts.scheme, parts.netloc, parts.path or "/", urlencode(query, doseq=True), parts.fragment))
        self.settings.setValue("last_device_id", device.device_id)
        self.settings.setValue("last_device_name", device.name)
        self.settings.setValue("last_connected_at", int(time.time()))
        self._refresh_overview()
        self.session_title.setText(f"Connecting · {device.name}")
        self.stack.setCurrentWidget(self.session_page)
        self.web_view.setUrl(QUrl(url))
        self.statusBar().showMessage(f"Opening {device.name}…")

    def _save_preferences(self) -> None:
        self.settings.setValue("host_port", self.port.value())
        self.settings.setValue("relay_url", self.relay_url.text().strip())
        self.settings.setValue("allow_input", self.allow_input.isChecked())
        self.settings.setValue("capture_audio", self.audio_enabled.isChecked())
        self.settings.setValue("video_encoder", self.video_encoder.currentData())
        self.settings.sync()
        if hasattr(self, "settings_status"):
            if self.host_server is not None:
                self.settings_status.setText("Settings saved. Stop and restart hosting to apply host-side changes.")
            else:
                self.settings_status.setText("Settings saved on this computer.")

    def toggle_host(self, enabled: bool) -> None:
        self._save_preferences()
        if enabled:
            try:
                self.start_host()
            except (OSError, RuntimeError, ValueError) as exc:
                self.host_enabled.blockSignals(True)
                self.host_enabled.setChecked(False)
                self.host_enabled.blockSignals(False)
                QMessageBox.critical(self, "Could not start hosting", str(exc))
        else:
            self.stop_host()
        self.refresh_host_status()

    def check_media_support(self) -> None:
        self.media_check_button.setEnabled(False)
        self.media_check_status.setText("Checking FFmpeg and audio devices…")
        try:
            result = media_capabilities()
            ffmpeg = os.path.basename(str(result["ffmpeg"])) if result["ffmpeg"] else "not found"
            encoder_names = {
                "nvenc": "NVIDIA NVENC",
                "qsv": "Intel Quick Sync",
                "amf": "AMD AMF",
                "vaapi": "VAAPI",
                "videotoolbox": "Apple VideoToolbox",
            }
            encoders = [encoder_names.get(name, name) for name in result["hardware_encoders"]]
            encoder_text = ", ".join(encoders) if encoders else "none detected (software fallback available)"
            audio_text = str(result["audio_output"]) or (
                f"unavailable: {result['audio_error']}" if result["audio_error"] else "not detected"
            )
            self.media_check_status.setText(
                f"FFmpeg: {ffmpeg}\nHardware: {encoder_text}\nAudio output: {audio_text}"
            )
        except (OSError, RuntimeError, ValueError) as exc:
            self.media_check_status.setText(f"Media check failed: {str(exc)[:160]}")
        finally:
            self.media_check_button.setEnabled(True)

    def start_host(self) -> None:
        if self.host_server is not None:
            return
        import uvicorn

        relay_url = self.relay_url.text().strip() or None
        config = HostConfig.from_env(
            bind="0.0.0.0",
            port=self.port.value(),
            relay_url=relay_url,
            allow_input=self.allow_input.isChecked(),
            capture_audio=self.audio_enabled.isChecked(),
            video_encoder=str(self.video_encoder.currentData() or "auto"),
        )
        host_app = create_host_app(config)
        self.host_runtime = host_app.state.runtime
        app_config = uvicorn.Config(
            host_app,
            host=config.bind,
            port=config.port,
            log_level="warning",
            access_log=False,
            log_config=None,
        )
        server = uvicorn.Server(app_config)
        errors: list[BaseException] = []

        def run_server() -> None:
            try:
                server.run()
            except (OSError, RuntimeError, ValueError) as exc:  # capture expected server startup failures
                errors.append(exc)

        thread = threading.Thread(target=run_server, name="LumenHost", daemon=True)
        thread.start()
        deadline = time.monotonic() + 6.0
        while not server.started and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.05)
        if not server.started:
            server.should_exit = True
            thread.join(timeout=1.5)
            self.host_runtime = None
            detail = str(errors[-1]) if errors else "The server exited before its socket became ready."
            if not detail.strip():
                detail = "The server exited before its socket became ready."
            raise RuntimeError(
                f"Hosting could not start on port {config.port}. {detail}\n\n"
                "Check whether another app is already using this port, then try a different Host port."
            )
        self.host_config = config
        self.host_server = server
        self.host_thread = thread
        self.settings_status.setText("Hosting is running. Your LAN address is ready to share.")
        QTimer.singleShot(100, self.refresh_host_status)

    def stop_host(self) -> None:
        if self.host_server is not None:
            self.host_server.should_exit = True
        if self.host_thread and self.host_thread.is_alive():
            self.host_thread.join(timeout=2.0)
        self.host_server = None
        self.host_thread = None
        self.host_config = None
        self.host_runtime = None
        self.settings_status.setText("Hosting is stopped.")

    def refresh_host_status(self) -> None:
        config = self.host_config
        if config is None:
            self._refresh_overview()
            self.host_status.setText("Hosting is off")
            self.host_urls.setText("Enable hosting in Settings to share this computer.")
            self.pairing_code.setText("— — — — — — — — — — — —")
            self.host_id_label.setText("Host ID: —")
            self._clear_trusted_devices("Enable hosting to manage paired devices.")
            return
        self._refresh_overview()
        self.host_status.setText("Host is running")
        urls = [f"http://127.0.0.1:{config.port}"]
        urls.extend(f"http://{address}:{config.port}" for address in _lan_addresses())
        if config.relay_url:
            urls.append(f"Relay: {config.relay_url}")
        self.host_urls.setText("\n".join(urls))
        self.host_id_label.setText(f"Host ID: {config.host_id}")
        self.pairing_code.setText(config.access_code)
        self._load_trusted_devices(config.port)

    def _clear_trusted_devices(self, message: str) -> None:
        while self.trusted_layout.count():
            item = self.trusted_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
        label = QLabel(message)
        label.setObjectName("muted")
        self.trusted_layout.addWidget(label)

    def _load_trusted_devices(self, port: int) -> None:
        runtime = self.host_runtime
        if runtime is None:
            self._clear_trusted_devices("Enable hosting to manage paired devices.")
            return
        devices = runtime.trust_store.list_devices()
        while self.trusted_layout.count():
            item = self.trusted_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
        if not devices:
            label = QLabel("No devices paired yet. Connect once using the pairing code above.")
            label.setObjectName("muted")
            self.trusted_layout.addWidget(label)
            return
        for device in devices:
            row = QHBoxLayout()
            name = QLabel(device.get("name", "Lumen device"))
            name.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            name.setObjectName("cardTitle")
            paired = QLabel("Paired")
            paired.setObjectName("muted")
            revoke = QPushButton("Revoke")
            device_id = str(device.get("device_id", ""))
            revoke.clicked.connect(lambda checked=False, key=device_id: self.revoke_device(port, key))
            row.addWidget(name, 1)
            row.addWidget(paired)
            row.addWidget(revoke)
            container = QWidget()
            container.setLayout(row)
            self.trusted_layout.addWidget(container)

    def revoke_device(self, port: int, device_id: str) -> None:
        runtime = self.host_runtime
        if not device_id or runtime is None:
            return
        try:
            runtime.trust_store.revoke(device_id)
        except OSError as exc:
            QMessageBox.warning(self, "Could not revoke device", str(exc))
        self._load_trusted_devices(port)

    def copy_host_id(self) -> None:
        if self.host_config:
            QApplication.clipboard().setText(self.host_config.host_id)
            self.statusBar().showMessage("Host ID copied", 2500)

    def copy_pairing_code(self) -> None:
        if self.host_config:
            QApplication.clipboard().setText(self.host_config.access_code)
            self.statusBar().showMessage("Pairing code copied", 2500)

    def closeEvent(self, event) -> None:
        self.stop_host()
        super().closeEvent(event)


def main() -> None:
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    app = QApplication(sys.argv)
    app.setApplicationName("Lumen")
    app.setOrganizationName("Lumen")
    app.setApplicationVersion(__version__)
    window = MainWindow()
    window.show()
    raise SystemExit(app.exec())


if __name__ == "__main__":
    main()
