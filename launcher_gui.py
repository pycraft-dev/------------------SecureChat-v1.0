"""GUI-лаунчер SecureChat в стиле Modern Minimalist Dark."""
from __future__ import annotations

import ctypes
import logging
import os
import queue
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import customtkinter as ctk  # type: ignore[reportMissingImports]
from PIL import Image, ImageTk  # type: ignore[reportMissingImports]

ROOT_DIR = Path(__file__).resolve().parent
LOG_PATH = ROOT_DIR / "launcher.log"
ICON_SOURCE = Path(r"C:\Users\GoLLu\проекты Curcor\app.ico")
ICON_TARGET = ROOT_DIR / "assets" / "icon.ico"
HIDDEN_FLAGS = subprocess.CREATE_NO_WINDOW

BG = "#1a1a1a"
BG_CARD = "#2b2b2b"
BG_ELEVATED = "#242424"
TEXT_PRIMARY = "#f3f4f6"
TEXT_SECONDARY = "#9ca3af"
ACCENT = "#3b82f6"
ACCENT_HOVER = "#2563eb"
SUCCESS = "#10b981"
DANGER = "#ef4444"
CORNER_RADIUS = 10

DESKTOP_DIR = ROOT_DIR / "desktop"
if str(DESKTOP_DIR) not in sys.path:
    sys.path.insert(0, str(DESKTOP_DIR))
try:
    from src.ui.clipboard_bindings import enable_clipboard_bindings  # type: ignore[reportMissingImports]
except Exception:  # noqa: BLE001
    def enable_clipboard_bindings(_widget: object) -> None:
        return


def configure_logging() -> None:
    """Настроить логирование лаунчера в файл."""
    logging.basicConfig(
        filename=LOG_PATH,
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
        encoding="utf-8",
    )


def ensure_icon_asset() -> Path | None:
    """Подготовить иконку приложения в assets/icon.ico."""
    ICON_TARGET.parent.mkdir(parents=True, exist_ok=True)
    if ICON_SOURCE.exists():
        shutil.copy2(ICON_SOURCE, ICON_TARGET)
        return ICON_TARGET
    if ICON_TARGET.exists():
        return ICON_TARGET
    return None


class LauncherApp(ctk.CTk):
    """Окно управления запуском backend/desktop/mobile."""

    def __init__(self) -> None:
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        super().__init__()
        self.title("SecureChat Launcher")
        self.geometry("920x700")
        self.minsize(400, 300)
        self.resizable(True, True)
        self.configure(fg_color=BG)

        self._icon_photo_ref: ImageTk.PhotoImage | None = None
        self._icon_ctk_ref: ctk.CTkImage | None = None

        self._status_var = ctk.StringVar(value="Готово к запуску.")
        self._server_state_var = ctk.StringVar(value="Сервер: проверка...")
        self._log_queue: queue.Queue[tuple[str, str]] = queue.Queue()
        self._server_proc: subprocess.Popen[str] | None = None
        self._launched_processes: dict[int, str] = {}

        self._server_state_label: ctk.CTkLabel | None = None
        self._log_tabview: ctk.CTkTabview | None = None
        self._log_boxes: dict[str, ctk.CTkTextbox] = {}

        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(120, self._set_window_icon)
        self.after(150, self._drain_log_queue)
        self.after(500, self._poll_server_status)

    def _set_window_icon(self) -> None:
        """Установить иконку окна через iconphoto + CTkImage."""
        icon_path = ensure_icon_asset()
        if icon_path is None:
            return
        try:
            image = Image.open(icon_path)
            self._icon_ctk_ref = ctk.CTkImage(light_image=image, dark_image=image, size=(32, 32))
            self._icon_photo_ref = ImageTk.PhotoImage(image)
            self.iconphoto(True, self._icon_photo_ref)
        except Exception as exc:  # noqa: BLE001
            logging.warning("Не удалось установить иконку: %s", exc)

    def _build_ui(self) -> None:
        """Собрать интерфейс лаунчера."""
        root_scroll = ctk.CTkScrollableFrame(self, fg_color=BG)
        root_scroll.pack(fill="both", expand=True, padx=12, pady=12)
        root_scroll.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            root_scroll,
            text="Панель запуска SecureChat",
            text_color=TEXT_PRIMARY,
            font=("Segoe UI", 20, "bold"),
        ).grid(row=0, column=0, sticky="w", padx=8, pady=(4, 8))

        self._server_state_label = ctk.CTkLabel(
            root_scroll,
            textvariable=self._server_state_var,
            text_color=TEXT_SECONDARY,
            font=("Segoe UI", 14, "bold"),
        )
        self._server_state_label.grid(row=1, column=0, sticky="w", padx=8, pady=(0, 10))

        actions = ctk.CTkFrame(root_scroll, fg_color=BG_ELEVATED, corner_radius=CORNER_RADIUS)
        actions.grid(row=2, column=0, sticky="ew", padx=4, pady=(0, 10))
        for idx in range(3):
            actions.grid_columnconfigure(idx, weight=1)

        def add_btn(row: int, col: int, text: str, command: object, span: int = 1) -> None:
            ctk.CTkButton(
                actions,
                text=text,
                command=command,  # type: ignore[arg-type]
                height=36,
                corner_radius=CORNER_RADIUS,
                fg_color=ACCENT,
                hover_color=ACCENT_HOVER,
                text_color=TEXT_PRIMARY,
                font=("Segoe UI", 13, "bold"),
            ).grid(row=row, column=col, columnspan=span, sticky="ew", padx=6, pady=6)

        add_btn(0, 0, "Запустить сервер (быстро)", self._start_server_fast)
        add_btn(0, 1, "Запустить сервер (с установкой зависимостей)", self._start_server_with_install)
        add_btn(0, 2, "Остановить сервер", self._stop_server)
        add_btn(1, 0, "Запустить desktop", self._start_desktop)
        add_btn(1, 1, "Запустить mobile", self._start_mobile)
        add_btn(1, 2, "Собрать desktop EXE", self._build_exe)
        add_btn(2, 0, "Запустить Docker Desktop", self._start_docker_desktop)
        add_btn(2, 1, "Docker: up --build", lambda: self._run_streamed(["cmd.exe", "/c", "docker compose up -d --build"], ROOT_DIR, "DOCKER_UP"))
        add_btn(2, 2, "Docker: down", lambda: self._run_streamed(["cmd.exe", "/c", "docker compose down"], ROOT_DIR, "DOCKER_DOWN"))
        add_btn(3, 0, "Собрать mobile APK", self._build_apk, span=3)

        ctk.CTkLabel(
            root_scroll,
            text="Встроенная консоль запуска",
            text_color=TEXT_PRIMARY,
            font=("Segoe UI", 14, "bold"),
        ).grid(row=3, column=0, sticky="w", padx=8, pady=(6, 4))

        self._log_tabview = ctk.CTkTabview(
            root_scroll,
            fg_color=BG_ELEVATED,
            segmented_button_fg_color=BG_CARD,
            segmented_button_selected_color=ACCENT,
            segmented_button_selected_hover_color=ACCENT_HOVER,
            segmented_button_unselected_color=BG_CARD,
            segmented_button_unselected_hover_color=BG_ELEVATED,
            text_color=TEXT_PRIMARY,
            corner_radius=CORNER_RADIUS,
            height=360,
        )
        self._log_tabview.grid(row=4, column=0, sticky="nsew", padx=4, pady=(0, 8))
        for channel in ("SYSTEM", "SERVER_FAST", "SERVER_INSTALL", "BUILD_EXE", "BUILD_APK", "DOCKER_UP", "DOCKER_DOWN"):
            self._ensure_log_channel(channel)
        self._append_log("SYSTEM", "=== Встроенная консоль запуска ===")

        ctk.CTkLabel(
            root_scroll,
            textvariable=self._status_var,
            text_color=TEXT_SECONDARY,
            font=("Segoe UI", 12),
            anchor="w",
        ).grid(row=5, column=0, sticky="ew", padx=8, pady=(2, 2))

        ctk.CTkLabel(
            root_scroll,
            text="Окна cmd скрыты. Прогресс смотрите в консоли выше.",
            text_color=TEXT_SECONDARY,
            font=("Segoe UI", 11),
        ).grid(row=6, column=0, sticky="w", padx=8, pady=(0, 2))

    def _ensure_log_channel(self, channel: str) -> ctk.CTkTextbox:
        """Создать вкладку консоли при первом использовании."""
        if self._log_tabview is None:
            raise RuntimeError("log tabview is not initialized")
        box = self._log_boxes.get(channel)
        if box is not None:
            return box
        tab = self._log_tabview.add(channel)
        tab.grid_columnconfigure(0, weight=1)
        tab.grid_rowconfigure(0, weight=1)
        box = ctk.CTkTextbox(
            tab,
            corner_radius=CORNER_RADIUS,
            fg_color=BG_CARD,
            text_color=TEXT_PRIMARY,
            font=("Consolas", 12),
        )
        box.grid(row=0, column=0, sticky="nsew", padx=6, pady=6)
        enable_clipboard_bindings(box)
        box.configure(state="disabled")
        self._log_boxes[channel] = box
        return box

    def _append_log(self, channel: str, line: str) -> None:
        """Добавить строку в встроенную консоль."""
        box = self._ensure_log_channel(channel)
        box.configure(state="normal")
        box.insert("end", line.rstrip("\n") + "\n")
        box.see("end")
        box.configure(state="disabled")

    def _drain_log_queue(self) -> None:
        """Перенести строки из очереди в виджет консоли."""
        while True:
            try:
                channel, line = self._log_queue.get_nowait()
            except queue.Empty:
                break
            self._append_log(channel, line)
        self.after(150, self._drain_log_queue)

    def _set_server_state_ui(self, running: bool) -> None:
        """Обновить текст и цвет статуса сервера."""
        if running:
            self._server_state_var.set("Сервер: запущен")
            color = SUCCESS
        else:
            self._server_state_var.set("Сервер: не запущен")
            color = DANGER
        if self._server_state_label is not None:
            self._server_state_label.configure(text_color=color)

    def _poll_server_status(self) -> None:
        """Обновлять статус backend-сервера по /health."""
        self._set_server_state_ui(self._is_server_running())
        self.after(2000, self._poll_server_status)

    def _is_server_running(self) -> bool:
        """Проверить, отвечает ли backend на /health."""
        try:
            request = urllib.request.Request("http://127.0.0.1:8000/health", method="GET")
            with urllib.request.urlopen(request, timeout=1.2) as response:
                return int(response.status) == 200
        except (urllib.error.URLError, TimeoutError, OSError):
            return False

    def _run_hidden(self, command: list[str], cwd: Path) -> subprocess.Popen[str] | None:
        """Запустить процесс скрыто (без cmd-окна)."""
        startup_info = subprocess.STARTUPINFO()
        startup_info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup_info.wShowWindow = 0
        try:
            process = subprocess.Popen(
                command,
                cwd=str(cwd),
                creationflags=HIDDEN_FLAGS,
                startupinfo=startup_info,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception as exc:  # noqa: BLE001
            logging.exception("Не удалось запустить команду: %s", command)
            self._status_var.set(f"Ошибка запуска: {exc}")
            return None
        logging.info("Команда запущена: %s (cwd=%s)", command, cwd)
        self._status_var.set(f"Запущено: {' '.join(command)}")
        self._log_queue.put(("SYSTEM", f"[SYSTEM] start hidden: {' '.join(command)}"))
        self._register_process(process, f"HIDDEN: {' '.join(command)}")
        return process

    def _run_streamed(
        self,
        command: list[str],
        cwd: Path,
        title: str,
        *,
        assign_server_proc: bool = False,
    ) -> None:
        """Запустить процесс скрыто и направить вывод в встроенную консоль."""
        startup_info = subprocess.STARTUPINFO()
        startup_info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup_info.wShowWindow = 0
        try:
            child_env = dict(os.environ)
            child_env["PYTHONUTF8"] = "1"
            child_env["PYTHONIOENCODING"] = "utf-8"
            process = subprocess.Popen(
                command,
                cwd=str(cwd),
                creationflags=HIDDEN_FLAGS,
                startupinfo=startup_info,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=child_env,
            )
        except Exception as exc:  # noqa: BLE001
            logging.exception("Не удалось запустить: %s", command)
            self._status_var.set(f"Ошибка запуска: {exc}")
            return

        if assign_server_proc:
            self._server_proc = process

        self._register_process(process, title)
        self._status_var.set(f"Запущено: {title}")
        self._log_queue.put((title, f"=== [{title}] START ==="))

        def reader() -> None:
            assert process.stdout is not None
            for line in process.stdout:
                self._log_queue.put((title, line.rstrip()))
            code = process.wait()
            self._log_queue.put((title, f"=== [{title}] EXIT ({code}) ==="))
            self._launched_processes.pop(process.pid, None)
            if assign_server_proc and self._server_proc is process:
                self._server_proc = None

        threading.Thread(target=reader, daemon=True).start()

    def _register_process(self, process: subprocess.Popen[str], label: str) -> None:
        """Сохранить процесс, запущенный через лаунчер."""
        self._launched_processes[process.pid] = label
        self._log_queue.put(("SYSTEM", f"[SYSTEM] tracked pid={process.pid} ({label})"))

    def _start_server_fast(self) -> None:
        """Запустить backend без установки зависимостей."""
        python_exe = ROOT_DIR / "backend" / ".venv" / "Scripts" / "python.exe"
        if self._is_server_running():
            self._status_var.set("Сервер уже запущен (backend отвечает на /health).")
            self._log_queue.put(("SYSTEM", "[SYSTEM] SERVER_FAST skip: backend already running"))
            return
        if self._server_proc is not None and self._server_proc.poll() is None:
            self._status_var.set("Сервер уже запущен.")
            return
        if not python_exe.exists():
            self._status_var.set("Не найден backend\\.venv. Сначала выполните запуск с установкой.")
            return
        self._run_streamed(
            [str(python_exe), "main.py"],
            ROOT_DIR / "backend",
            "SERVER_FAST",
            assign_server_proc=True,
        )
        self.after(1200, self._poll_server_status)

    def _start_server_with_install(self) -> None:
        """Запустить backend через bat-скрипт с установкой зависимостей."""
        script = ROOT_DIR / "backend" / "run_server.bat"
        if not script.exists():
            self._status_var.set("Не найден backend/run_server.bat.")
            return
        if self._is_server_running():
            self._status_var.set("Сервер уже запущен (backend отвечает на /health).")
            self._log_queue.put(("SYSTEM", "[SYSTEM] SERVER_INSTALL skip: backend already running"))
            return
        if self._server_proc is not None and self._server_proc.poll() is None:
            self._status_var.set("Сервер уже запущен.")
            return
        self._run_streamed(
            ["cmd.exe", "/c", "run_server.bat"],
            ROOT_DIR / "backend",
            "SERVER_INSTALL",
            assign_server_proc=True,
        )
        self.after(1500, self._poll_server_status)

    def _stop_server(self) -> None:
        """Остановить процесс сервера, если он запущен из лаунчера."""
        if self._server_proc is None or self._server_proc.poll() is not None:
            self._status_var.set("Сервер не запущен из лаунчера.")
            return
        try:
            self._server_proc.terminate()
            self._status_var.set("Отправлен сигнал остановки серверу.")
            self._log_queue.put(("SYSTEM", "[SYSTEM] SERVER stop requested"))
        except Exception as exc:  # noqa: BLE001
            self._status_var.set(f"Ошибка остановки сервера: {exc}")

    def _start_desktop(self) -> None:
        """Запустить desktop-клиент."""
        desktop_dir = ROOT_DIR / "desktop"
        pythonw_exe = desktop_dir / ".venv" / "Scripts" / "pythonw.exe"
        python_exe = desktop_dir / ".venv" / "Scripts" / "python.exe"
        if pythonw_exe.exists():
            self._run_hidden([str(pythonw_exe), "main.py"], desktop_dir)
            return
        if python_exe.exists():
            self._run_hidden([str(python_exe), "main.py"], desktop_dir)
            return
        self._status_var.set("Не найден desktop\\.venv. Создайте окружение для desktop.")

    def _start_mobile(self) -> None:
        """Запустить mobile-клиент."""
        mobile_dir = ROOT_DIR / "mobile"
        python_exe = mobile_dir / ".venv" / "Scripts" / "python.exe"
        if python_exe.exists():
            self._run_hidden([str(python_exe), "main.py"], mobile_dir)
            return
        self._status_var.set("Не найден mobile\\.venv. Создайте окружение для mobile.")

    def _build_exe(self) -> None:
        """Собрать desktop EXE."""
        script = ROOT_DIR / "build_exe.bat"
        if not script.exists():
            self._status_var.set("Не найден build_exe.bat в корне проекта.")
            return
        self._run_streamed(["cmd.exe", "/c", "build_exe.bat"], ROOT_DIR, "BUILD_EXE")

    def _build_apk(self) -> None:
        """Собрать mobile APK."""
        script = ROOT_DIR / "build_apk.bat"
        if not script.exists():
            self._status_var.set("Не найден build_apk.bat в корне проекта.")
            return
        self._run_streamed(["cmd.exe", "/c", "build_apk.bat"], ROOT_DIR, "BUILD_APK")

    def _start_docker_desktop(self) -> None:
        """Запустить Docker Desktop (Windows)."""
        candidates = [
            Path(r"C:\Program Files\Docker\Docker\Docker Desktop.exe"),
            Path(r"C:\Program Files (x86)\Docker\Docker\Docker Desktop.exe"),
            Path.home() / "AppData" / "Local" / "Programs" / "Docker" / "Docker" / "Docker Desktop.exe",
        ]
        for exe in candidates:
            if not exe.exists():
                continue
            self._run_hidden([str(exe)], ROOT_DIR)
            self._status_var.set("Docker Desktop запускается...")
            return
        self._status_var.set("Docker Desktop не найден. Установите Docker Desktop.")

    def _kill_process_tree(self, pid: int, label: str) -> None:
        """Завершить процесс и дочерние через taskkill."""
        try:
            result = subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=HIDDEN_FLAGS,
            )
            if result.returncode == 0:
                self._log_queue.put(("SYSTEM", f"[SYSTEM] stopped pid={pid} ({label})"))
            else:
                stderr = (result.stderr or "").strip()
                self._log_queue.put(("SYSTEM", f"[SYSTEM] taskkill pid={pid} failed: {stderr or result.returncode}"))
        except Exception as exc:  # noqa: BLE001
            self._log_queue.put(("SYSTEM", f"[SYSTEM] taskkill exception pid={pid}: {exc}"))

    def _on_close(self) -> None:
        """Закрыть лаунчер и остановить все процессы, запущенные им."""
        items = list(self._launched_processes.items())
        for pid, label in items:
            self._kill_process_tree(pid, label)
        self._launched_processes.clear()
        self._server_proc = None
        self.destroy()


def main() -> None:
    """Точка входа лаунчера."""
    configure_logging()
    _hide_console_window()
    app = LauncherApp()
    app.mainloop()


def _hide_console_window() -> None:
    """Скрыть консольное окно процесса (Windows)."""
    try:
        kernel32 = ctypes.windll.kernel32
        user32 = ctypes.windll.user32
        hwnd = kernel32.GetConsoleWindow()
        if hwnd:
            user32.ShowWindow(hwnd, 0)
    except Exception:
        pass


if __name__ == "__main__":
    main()
