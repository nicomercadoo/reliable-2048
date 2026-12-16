#!/usr/bin/env python3
"""
OASIs-LLM CLI: interfaz de terminal para evaluar y refinar oráculos con LLMs
(OpenRouter). La lógica vive en oasis_llm_core.py.

Interfaz inline: todo lo que se imprime queda en el scrollback como historial.
Ctrl+C / Ctrl+D salen (de la sesión actual, o de la CLI desde el menú principal).
"""

import argparse
import os
import re
import shutil
import sys
import textwrap
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from oasis_llm_core import (
    DEFAULT_MODEL,
    DEFAULT_OUTPUT_DIR,
    MissingApiKeyError,
    OasisSession,
    resolve_api_key,
)

try:
    import readline
except ImportError:  # p. ej. Windows
    readline = None

try:
    import select
    import termios
    import tty
except ImportError:
    termios = None

# ---------------------------------------------------------------------------
# Estilos y cajas
# ---------------------------------------------------------------------------

USE_COLOR = sys.stdout.isatty() and not os.environ.get("NO_COLOR")


def _ansi(code: str) -> str:
    return f"\033[{code}m" if USE_COLOR else ""


RESET = _ansi("0")
BOLD = _ansi("1")
DIM = _ansi("2")
RED = _ansi("31")
GREEN = _ansi("32")
YELLOW = _ansi("33")
MAGENTA = _ansi("35")
CYAN = _ansi("36")

ANSI_RE = re.compile(r"\033\[[0-9;]*m")
# Secuencias de escape y caracteres de control (salvo \n y \t) en texto del modelo
CONTROL_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|[\x00-\x08\x0b-\x1f\x7f]")

Item = Tuple[str, str]  # (texto, estilo ANSI)


def term_width() -> int:
    return max(40, min(shutil.get_terminal_size((100, 24)).columns, 100))


def box(title: str, items: List[Item], color: str = "") -> str:
    """Dibuja un recuadro con box-drawing; cada item es (texto, estilo)."""
    width = term_width()
    inner = width - 4
    label = f" {title} "[:inner] if title else ""
    top = "╭─" + label + "─" * (width - 3 - len(label)) + "╮"
    lines = [f"{color}{top}{RESET}"]
    for text, style in items:
        text = text.expandtabs(4)
        indent = text[: len(text) - len(text.lstrip())]
        if len(indent) >= inner // 2:
            indent = ""
        wrapped = textwrap.wrap(
            text,
            inner,
            subsequent_indent=indent,
            replace_whitespace=False,
            break_long_words=True,
        ) or [""]
        for chunk in wrapped:
            pad = " " * (inner - len(chunk))
            lines.append(
                f"{color}│{RESET} {style}{chunk}{RESET}{pad} {color}│{RESET}"
            )
    lines.append(f"{color}╰{'─' * (width - 2)}╯{RESET}")
    return "\n".join(lines)


def show(title: str, items: List[Item], color: str = "") -> None:
    print(box(title, items, color))
    print()


def plain(lines: List[str], style: str = "") -> List[Item]:
    return [(line, style) for line in lines]


# ---------------------------------------------------------------------------
# Presentación de la respuesta del modelo
# ---------------------------------------------------------------------------


def classify_response(content: str, is_final: bool) -> Tuple[str, str]:
    """Devuelve (título, color) del recuadro según el tipo de respuesta."""
    if is_final:
        return "Modelo · no puede ser refinada", GREEN
    head = content.split("```", 1)[0].lower()
    if "falso positivo" in head:
        return "Modelo · Falso Positivo (demasiado fuerte)", YELLOW
    if "falso negativo" in head:
        return "Modelo · Falso Negativo (demasiado débil)", MAGENTA
    return "Modelo", CYAN


def response_items(content: str) -> List[Item]:
    """Convierte la respuesta en items: fences -> separadores, diff en rojo/verde."""
    items: List[Item] = []
    lang: Optional[str] = None  # lenguaje del bloque abierto, None si estamos fuera
    for line in CONTROL_RE.sub("", content).splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            if lang is None:
                lang = stripped[3:].strip().lower() or "code"
                items.append((f"┄┄ {lang} ┄┄", DIM))
            else:
                lang = None
                items.append(("┄┄┄┄", DIM))
            continue
        style = ""
        if lang == "diff":
            if line.startswith("-"):
                style = RED
            elif line.startswith("+"):
                style = GREEN
        items.append((line, style))
    return items


# ---------------------------------------------------------------------------
# Entrada: edición de línea, menús de una tecla y spinner
# ---------------------------------------------------------------------------


def setup_line_editing() -> None:
    """Historial solo de esta ejecución y atajos de edición."""
    if readline is None:
        return
    readline.clear_history()
    try:
        readline.set_auto_history(False)
    except AttributeError:
        pass
    if "libedit" in (readline.__doc__ or ""):
        binds = ["bind ^H ed-delete-prev-word"]
    else:
        binds = [
            r'"\C-h": backward-kill-word',  # Ctrl+Backspace en la mayoría de terminales
            r'"\e[127;5u": backward-kill-word',  # Ctrl+Backspace (CSI-u, kitty)
            r'"\e\x7f": backward-kill-word',  # Alt+Backspace
            r'"\e[1;5D": backward-word',  # Ctrl+Izquierda
            r'"\e[1;5C": forward-word',  # Ctrl+Derecha
        ]
    for bind in binds:
        readline.parse_and_bind(bind)


def remember(text: str) -> None:
    """Agrega una aserción al historial de ↑/↓ (sin duplicar la última)."""
    if readline is None or not text:
        return
    n = readline.get_current_history_length()
    if n and readline.get_history_item(n) == text:
        return
    readline.add_history(text)


def read_line(prompt: str, prefill: str = "") -> str:
    """Lee una línea con edición (cursor, Ctrl+Backspace, ↑/↓ historial)."""
    interactive = readline is not None and sys.stdin.isatty()
    shown = prompt
    if interactive:
        # Los escapes ANSI del prompt van entre \001..\002 para que readline
        # calcule bien el ancho.
        shown = ANSI_RE.sub(lambda m: f"\001{m.group(0)}\002", prompt)
    hidden = False
    if interactive and prefill:
        readline.set_startup_hook(lambda: readline.insert_text(prefill))
        # La línea precargada ya es la última del historial: se oculta mientras se
        # edita para que la primera ↑ vaya directo a la versión anterior.
        n = readline.get_current_history_length()
        if n and readline.get_history_item(n) == prefill:
            readline.remove_history_item(n - 1)
            hidden = True
    try:
        return input(shown).strip()
    finally:
        if interactive:
            readline.set_startup_hook(None)
        if hidden:
            readline.add_history(prefill)


def read_key(prompt: str, keys: Dict[str, str], default: Optional[str] = None) -> str:
    """Menú de una sola tecla (sin Enter). `keys` mapea tecla -> etiqueta."""
    print(prompt, end=" ", flush=True)
    if termios is None or not sys.stdin.isatty():
        while True:
            line = sys.stdin.readline()
            if line == "":
                raise EOFError
            key = line.strip()[:1].lower() or (default or "")
            if key in keys:
                print(f"» {keys[key]}")
                return key
    fd = sys.stdin.fileno()
    saved = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        while True:
            raw = os.read(fd, 1)
            if not raw or raw == b"\x04":
                raise EOFError
            if raw == b"\x03":
                raise KeyboardInterrupt
            if raw == b"\x1b":  # descartar secuencias de flechas, etc.
                while select.select([fd], [], [], 0.02)[0]:
                    os.read(fd, 32)
                continue
            key = raw.decode("utf-8", "ignore").lower()
            if key in ("\r", "\n") and default:
                key = default
            if key in keys:
                break
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, saved)
    print(f"» {keys[key]}")
    return key


def ask_model(session: OasisSession) -> Tuple[str, float]:
    """Consulta al modelo mostrando un spinner; devuelve (contenido, segundos)."""
    start = time.monotonic()
    if not sys.stdout.isatty():
        print("Consultando al modelo...")
        return session.record(session.fetch()), time.monotonic() - start

    result: Dict[str, object] = {}

    def work() -> None:
        try:
            result["msg"] = session.fetch()
        except BaseException as exc:  # se relanza en el hilo principal
            result["error"] = exc

    worker = threading.Thread(target=work, daemon=True)
    worker.start()
    frames = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
    i = 0
    try:
        while worker.is_alive():
            elapsed = int(time.monotonic() - start)
            sys.stdout.write(
                f"\r\033[2K{DIM}{frames[i % len(frames)]} Consultando al modelo… {elapsed}s{RESET}"
            )
            sys.stdout.flush()
            i += 1
            worker.join(0.1)
    finally:
        sys.stdout.write("\r\033[2K")
        sys.stdout.flush()
    if "error" in result:
        raise result["error"]  # type: ignore[misc]
    return session.record(result["msg"]), time.monotonic() - start  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Sesión interactiva
# ---------------------------------------------------------------------------

PROMPT = f"{BOLD}{CYAN}❯{RESET} "
HINT = f"{DIM}↑/↓ historial · Ctrl+Backspace borra palabra · Ctrl+C/D salir{RESET}"


def converse(session: OasisSession) -> str:
    """Bucle de consulta/refinamiento. Devuelve 'final' o 'error'."""
    while True:
        version = len(session.versions)
        show(
            f"Aserción v{version} · modo {session.mode}",
            plain([session.current]),
            CYAN,
        )
        try:
            content, seconds = ask_model(session)
        except (KeyboardInterrupt, EOFError):
            raise
        except Exception as exc:
            show("Error al consultar la API", plain([str(exc)], RED), RED)
            return "error"

        final = session.is_final(content)
        title, color = classify_response(content, final)
        show(title, response_items(content), color)
        print(f"{DIM}respuesta en {seconds:.0f}s{RESET}\n")

        if final:
            session.accept()
            return "final"

        print(f"Refiná la aserción según el feedback y presioná Enter. {HINT}")
        while True:
            new = read_line(PROMPT, prefill=session.current)
            if new:
                break
        remember(new)
        session.refine(new)
        print()


def run_session(session: OasisSession, output_dir: Path) -> Optional[str]:
    """Corre una sesión completa, la guarda en Markdown y devuelve la decisión."""
    status = "interrupted"
    try:
        status = converse(session)
    except (KeyboardInterrupt, EOFError):
        print()

    saved: Optional[Path] = None
    try:
        saved = session.save(output_dir)
    except Exception as exc:
        show(
            "No se pudo guardar el registro",
            plain([f"{output_dir}: {exc}"], RED),
            RED,
        )

    if status == "final":
        title, color = "Resultado · sesión finalizada", GREEN
        items = [("Aserción final (el modelo no puede refinarla más):", BOLD)]
        items.append((session.decision or "", GREEN))
    elif status == "error":
        title, color = "Sesión terminada por error", RED
        items = [("Sin decisión.", "")]
    else:
        title, color = "Sesión terminada sin decisión", YELLOW
        items = [("Saliste antes de que el modelo indicara que no puede refinarse.", "")]
    if len(session.versions) > 1:
        items.append(("", ""))
        items.append(("Historial de versiones:", BOLD))
        for n, version in enumerate(session.versions, start=1):
            items.append((f"{n}. {version}", ""))
    if saved:
        items.append(("", ""))
        items.append((f"Conversación guardada en {saved}", DIM))
    show(title, items, color)
    return session.decision


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

MODE_KEYS = {"p": "fp · Falso Positivo", "n": "fn · Falso Negativo", "a": "auto"}
MODE_BY_KEY = {"p": "fp", "n": "fn", "a": "auto"}
KEY_BY_MODE = {v: k for k, v in MODE_BY_KEY.items()}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="CLI de OASIs con LLMs para refinamiento de oráculos (Falsos Positivos y Falsos Negativos)."
    )
    parser.add_argument(
        "-s",
        "--source",
        type=Path,
        default=Path("src/main/java/ar/edu/unrc/sortedList/SortedList.java"),
        help="Ruta al archivo fuente Java (default: SortedList.java)",
    )
    parser.add_argument(
        "-a",
        "--assertion",
        type=str,
        default=None,
        help="Evaluar una aserción específica pasada por parámetro en modo directo",
    )
    parser.add_argument(
        "-m",
        "--mode",
        choices=["fp", "fn", "auto"],
        default="auto",
        help="Tipo de análisis: 'fp' (Falso Positivo -> generar test JUnit 4/Hamcrest), 'fn' (Falso Negativo -> generar mutante), 'auto' (detectar tipo)",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=DEFAULT_MODEL,
        help=f"Modelo de OpenRouter a utilizar (default: {DEFAULT_MODEL})",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"Carpeta donde se guardarán las conversaciones en Markdown (default: {DEFAULT_OUTPUT_DIR})",
    )
    parser.add_argument(
        "-k",
        "--api-key",
        type=str,
        default=None,
        help="API key de OpenRouter (default: env OPENROUTER_API_KEY, o api_key.py)",
    )
    args = parser.parse_args()

    try:
        api_key = resolve_api_key(args.api_key)
    except MissingApiKeyError as exc:
        print(f"{RED}Error: {exc}{RESET}")
        sys.exit(1)

    if not args.source.exists():
        print(f"{RED}Error: No se encontró el código fuente en '{args.source}'.{RESET}")
        print("Indicá la ruta correcta con: python3 oasis_llm.py -s ruta/a/Clase.java")
        sys.exit(1)

    source_code = args.source.read_text(encoding="utf-8")
    setup_line_editing()

    def new_session(assertion: str, mode: str) -> OasisSession:
        return OasisSession(
            source_code=source_code,
            assertion=assertion,
            mode=mode,
            model=args.model,
            source_path=args.source,
            api_key=api_key,
        )

    print()
    show(
        "OASIs-LLM · Refinamiento interactivo de oráculos",
        [
            ("Programa : " + str(args.source), ""),
            ("Modelo   : " + args.model, ""),
            ("Salida   : " + str(args.output), ""),
        ],
        CYAN,
    )

    # Modo directo: una única aserción pasada por CLI
    if args.assertion:
        remember(args.assertion)
        run_session(new_session(args.assertion, args.mode), args.output)
        return

    decisions: List[Tuple[str, str]] = []
    try:
        while True:
            choice = read_key(
                f"{BOLD}[e]{RESET} evaluar aserción  {BOLD}[v]{RESET} ver resumen  "
                f"{DIM}(Ctrl+C/D salir){RESET}",
                {"e": "evaluar aserción", "v": "ver resumen"},
            )
            if choice == "v":
                if decisions:
                    items: List[Item] = []
                    for original, final in decisions:
                        items.append((f"Original : {original}", ""))
                        items.append((f"Decisión : {final}", GREEN))
                        items.append(("", ""))
                    show("Resumen de decisiones", items[:-1], GREEN)
                else:
                    show("Resumen de decisiones", plain(["Aún no hay decisiones."], DIM))
                continue

            try:
                print(f"\nAserción a evaluar {HINT}")
                assertion = read_line(PROMPT)
                if not assertion:
                    print()
                    continue
                remember(assertion)
                mode_key = read_key(
                    f"Modo: {BOLD}[p]{RESET} fp  {BOLD}[n]{RESET} fn  {BOLD}[a]{RESET} auto  "
                    f"{DIM}(Enter = {args.mode}){RESET}",
                    MODE_KEYS,
                    default=KEY_BY_MODE[args.mode],
                )
            except (KeyboardInterrupt, EOFError):
                print()  # cancelar la carga vuelve al menú
                continue

            print()
            result = run_session(new_session(assertion, MODE_BY_KEY[mode_key]), args.output)
            if result:
                decisions.append((assertion, result))
    except (KeyboardInterrupt, EOFError):
        print(f"\n{DIM}Hasta luego.{RESET}")


if __name__ == "__main__":
    main()
