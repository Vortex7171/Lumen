from __future__ import annotations

import json
import os
import socket
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

from PySide6.QtCore import QSettings, QTimer, QUrl, Qt
from PySide6.QtGui import QAction, QFont
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QFormLayout,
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
        self.resize(1180, 760)
        self.setMinimumSize(900, 620)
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

        brand = QLabel("◈  Lumen")
        brand.setObjectName("brand")
        side_layout.addWidget(brand)
        tagline = QLabel("REMOTE DESKTOP")
        tagline.setObjectName("tagline")
        side_layout.addWidget(tagline)
        side_layout.addSpacing(30)

        self.stack = QStackedWidget()
        self.nav_buttons: list[QPushButton] = []
        for label, index in (("▦   Computers", 0), ("▣   Host this PC", 1), ("⚙   Settings", 2)):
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

        self.devices_page = self._build_devices_page()
        self.host_page = self._build_host_page()
        self.settings_page = self._build_settings_page()
        self.session_page = self._build_session_page()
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
        self.allow_input.setChecked(False)
        form.addWidget(self.allow_input)
        warning = QLabel("Remote input is off by default. Only enable it for people you trust. Your host pairing code is required for a new device; paired devices receive their own revocable token.")
        warning.setObjectName("muted")
        warning.setWordWrap(True)
        form.addWidget(warning)

        self.settings_status = QLabel("Changes are saved automatically when you enable or disable hosting.")
        self.settings_status.setObjectName("muted")
        form.addWidget(self.settings_status)
        layout.addWidget(card)
        layout.addStretch(1)

        self.host_enabled.toggled.connect(self.toggle_host)
        return page

    def _build_session_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(16, 14, 16, 16)
        layout.setSpacing(10)
        top = QHBoxLayout()
        back = QPushButton("←  Computers")
        back.clicked.connect(lambda: self.show_page(0))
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
            QWidget { background: #0c111a; color: #edf2fa; font-family: "Segoe UI", "Inter", sans-serif; font-size: 13px; }
            #sidebar { background: #101722; border-right: 1px solid #263244; }
            #brand { color: #f3f6ff; font-size: 24px; font-weight: 750; padding-left: 3px; }
            #tagline, #sectionLabel { color: #8593a9; font-size: 10px; font-weight: 750; letter-spacing: 1.6px; }
            #sideStatus { color: #66758d; font-size: 9px; letter-spacing: 0.8px; }
            #navButton { text-align: left; color: #a9b4c6; border: 0; border-radius: 8px; padding: 12px 10px; font-weight: 600; }
            #navButton:hover { background: #1b2637; color: #ffffff; }
            #navButton:checked { background: #273654; color: #c5d0ff; }
            #pageTitle { font-size: 29px; font-weight: 720; letter-spacing: -1px; }
            #muted { color: #8d9bb0; }
            #card { background: #141e2b; border: 1px solid #2b394e; border-radius: 13px; }
            #cardTitle { font-size: 17px; font-weight: 700; }
            #pairingCode { font-family: Consolas, monospace; font-size: 21px; font-weight: 750; letter-spacing: 2px; color: #c4ceff; }
            #hostId { font-family: Consolas, monospace; font-size: 14px; font-weight: 650; color: #c4ceff; }
            #bottomHint { color: #77869c; font-size: 11px; padding: 8px 2px; }
            #sessionTitle { font-size: 15px; font-weight: 700; }
            QPushButton { background: #202c3e; border: 1px solid #3a4a63; border-radius: 7px; padding: 9px 13px; color: #e4ebf7; }
            QPushButton:hover { background: #2a3a53; }
            QPushButton:disabled { color: #647187; background: #17202d; }
            #primaryButton { background: #94a5ff; border: 0; color: #0c1426; font-weight: 750; padding: 10px 16px; }
            #primaryButton:hover { background: #b0bcff; }
            QLineEdit, QSpinBox { background: #0c131e; border: 1px solid #35445a; border-radius: 7px; padding: 9px; color: #edf2fa; selection-background-color: #6579d8; }
            QLineEdit:focus, QSpinBox:focus { border-color: #8fa0ff; }
            QCheckBox { spacing: 9px; color: #d9e2f1; }
            QCheckBox::indicator { width: 17px; height: 17px; border: 1px solid #52617a; border-radius: 4px; background: #0d1521; }
            QCheckBox::indicator:checked { background: #91a2ff; border-color: #91a2ff; }
            #largeCheck { font-size: 15px; font-weight: 700; }
            QScrollArea { background: transparent; }
            QScrollBar:vertical { background: #111a27; width: 9px; margin: 2px; }
            QScrollBar::handle:vertical { background: #37465d; border-radius: 4px; min-height: 24px; }
            QStatusBar { color: #8794a8; background: #101722; border-top: 1px solid #263244; }
            QLabel#dialogTitle { font-size: 20px; font-weight: 750; }
        """)

    def show_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        for i, button in enumerate(self.nav_buttons):
            button.setChecked(i == index)
        if index == 0:
            self.refresh_devices()
        elif index == 1:
            self.refresh_host_status()
        elif index == 2:
            self.settings_status.setText("Hosting is controlled here. Disabling it stops the local host.")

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
        self.session_title.setText(f"Connecting · {device.name}")
        self.stack.setCurrentWidget(self.session_page)
        self.web_view.setUrl(QUrl(url))
        self.statusBar().showMessage(f"Opening {device.name}…")

    def toggle_host(self, enabled: bool) -> None:
        self.settings.setValue("host_port", self.port.value())
        self.settings.setValue("relay_url", self.relay_url.text().strip())
        if enabled:
            try:
                self.start_host()
            except Exception as exc:
                self.host_enabled.blockSignals(True)
                self.host_enabled.setChecked(False)
                self.host_enabled.blockSignals(False)
                QMessageBox.critical(self, "Could not start hosting", str(exc))
        else:
            self.stop_host()
        self.refresh_host_status()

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
        )
        host_app = create_host_app(config)
        self.host_runtime = host_app.state.runtime
        app_config = uvicorn.Config(
            host_app,
            host=config.bind,
            port=config.port,
            log_level="warning",
            access_log=False,
        )
        server = uvicorn.Server(app_config)
        thread = threading.Thread(target=server.run, name="LumenHost", daemon=True)
        thread.start()
        self.host_config = config
        self.host_server = server
        self.host_thread = thread
        self.settings_status.setText("Host startup requested. The host status will update when it is listening.")
        QTimer.singleShot(700, self.refresh_host_status)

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
            self.host_status.setText("Hosting is off")
            self.host_urls.setText("Enable hosting in Settings to share this computer.")
            self.pairing_code.setText("— — — — — — — — — — — —")
            self.host_id_label.setText("Host ID: —")
            self._clear_trusted_devices("Enable hosting to manage paired devices.")
            return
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
            revoke.clicked.connect(lambda checked=False, key=device.get("device_id", ""): self.revoke_device(port, key))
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

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt override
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
