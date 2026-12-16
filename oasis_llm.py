#!/usr/bin/env python3
"""
OASIs-LLM CLI: Herramienta interactiva para evaluación y refinamiento de oráculos
utilizando LLMs a través de OpenRouter.
"""

import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import requests

API_KEY: Optional[str] = None


def resolve_api_key(cli_key: Optional[str] = None) -> str:
    """Prioridad: argumento --api-key > variable OPENROUTER_API_KEY > api_key.py"""
    key = cli_key or os.environ.get("OPENROUTER_API_KEY")
    if key:
        return key
    try:
        from api_key import API_KEY as file_key
    except ImportError:
        print(
            "❌ No se encontró API key: usá --api-key, la variable OPENROUTER_API_KEY "
            "o creá api_key.py con API_KEY = '...'"
        )
        sys.exit(1)
    return file_key


OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODEL = "nvidia/nemotron-3-ultra-550b-a55b:free"
DEFAULT_OUTPUT_DIR = Path("oasis-conversations")
NON_REFINABLE_RESULT = "Resultado: La aserción no puede ser refinada"

SYSTEM_PROMPT = """Eres una herramienta de verificación formal basada en la metodología OASIs (Oracle Assessment and Improvement) para programas Java.
Tu único rol es emitir feedback mínimo y estricto: únicamente el tipo de aserción (Falso Positivo / demasiado fuerte o Falso Negativo / demasiado débil) junto con el test o mutante correspondiente, o bien indicar que la aserción no puede ser refinada.

RESTRICCIONES ESTRICTAS:
- Limita tu respuesta EXCLUSIVAMENTE a uno de estos tres casos (nunca combines casos):
  1. `Falso Positivo (demasiado fuerte)` junto con un único test en JUnit 4.
  2. `Falso Negativo (demasiado débil)` junto con un único mutante en formato `diff` (solo el método afectado).
  3. `Resultado: La aserción no puede ser refinada` (sin código ni explicaciones) cuando la aserción ya es adecuada y no puede refinarse.
- NO incluyas explicaciones, análisis de propiedades, comentarios que insinúen cómo corregir la aserción, introducciones ni conclusiones.
- NUNCA propongas, sugieras, reescribas, debilites, fortalezcas ni refines la aserción o invariante (ni siquiera si el usuario lo solicita). El refinamiento es decisión exclusiva del usuario.
- Si el tipo es Falso Positivo, genera ÚNICAMENTE un test en JUnit 4 y NO generes ni menciones mutantes.
- Si el tipo es Falso Negativo, genera ÚNICAMENTE un mutante en Java y NO generes ni menciones tests.
- Si la aserción no puede ser refinada, NO generes tests ni mutantes.
- No utilices emojis en tus respuestas.

REGLAS PARA CADA TIPO:
1. FALSO POSITIVO (Aserción demasiado fuerte):
   - Genera un caso de prueba concreto en JUnit 4 (`org.junit.Test`) que ejecute comportamiento válido del programa y VIOLE la aserción.
   - Usa únicamente aserciones de JUnit 4 (`org.junit.Assert.*`) o aserciones de Hamcrest para JUnit 4 (`org.hamcrest.MatcherAssert.assertThat` junto con `org.hamcrest.Matchers.*`). No uses JUnit 5 ni AssertJ.
   - NO agregues comentarios dentro del código del test salvo que sean estrictamente necesarios para entender la mecánica del código. Cualquier comentario que dé información de más (como explicar por qué debería fallar o violarse la aserción, justificar el caso de prueba o sugerir cambios) es inválido y está prohibido.

2. FALSO NEGATIVO (Aserción demasiado débil):
   - Genera un MUTANTE concreto del código Java (un cambio sintáctico pequeño que introduzca un bug semántico) tal que la aserción actual siga evaluando a true (el mutante sobrevive).
   - Muestra ÚNICAMENTE el método donde ocurre el cambio del código (NO incluyas el resto de la clase, ni otros métodos, ni la declaración completa de la clase).
   - Presenta el método mutado en formato `diff` (bloque ```diff), marcando con `-` la línea original y con `+` la línea mutada (y dejando las demás líneas del método con un espacio inicial, sin encabezados de git como `---`, `+++` ni `@@`).

3. NO PUEDE SER REFINADA:
   - Si detectas que la aserción es adecuada y no puede ser refinada (no corresponde a un falso positivo ni a un falso negativo), responde ÚNICAMENTE con la línea `Resultado: La aserción no puede ser refinada`.

FORMATO OBLIGATORIO DE RESPUESTA:
- Si es Falso Positivo:
Tipo de aserción: Falso Positivo (demasiado fuerte)

```java
<código del test en JUnit 4 / Hamcrest-JUnit 4>
```

- Si es Falso Negativo:
Tipo de aserción: Falso Negativo (demasiado débil)

```diff
<únicamente el método mutado, con '-' en la línea original y '+' en la línea mutada>
```

- Si no puede ser refinada:
Resultado: La aserción no puede ser refinada

Responde siempre en español y respetando estrictamente este formato."""


def call_llm(messages: List[Dict], model: str = DEFAULT_MODEL) -> Dict:
    """
    Realiza la consulta a OpenRouter preservando reasoning_details.
    """
    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "messages": messages,
        "reasoning": {"enabled": True},
    }

    response = requests.post(
        url=OPENROUTER_URL,
        headers=headers,
        data=json.dumps(payload),
        timeout=120,
    )
    response.raise_for_status()
    data = response.json()

    if "choices" not in data or not data["choices"]:
        raise RuntimeError(f"Respuesta inesperada de la API: {data}")

    return data["choices"][0]["message"]


def build_initial_prompt(
    source_code: str,
    assertion: str,
    mode: str,
) -> str:
    if mode == "fp":
        task = (
            "Tipo de aserción indicado: **Falso Positivo (demasiado fuerte)**.\n"
            "Responde ÚNICAMENTE indicando el tipo de aserción y generando un test en **JUnit 4** "
            "(usando aserciones de JUnit 4 `org.junit.Assert.*` o aserciones de Hamcrest para JUnit 4 "
            "`org.hamcrest.MatcherAssert.assertThat` / `org.hamcrest.Matchers.*`) que ejecute comportamiento válido "
            "de la clase y viole esta aserción.\n"
            "No incluyas comentarios en el test salvo que sean estrictamente necesarios (nunca expliques en comentarios por qué falla o se viola la aserción).\n"
            f"Si detectas que la aserción no puede ser refinada (no existe comportamiento válido que la viole), responde ÚNICAMENTE:\n{NON_REFINABLE_RESULT}\n"
            "No agregues explicaciones adicionales, mutantes ni propuestas de refinamiento."
        )
    elif mode == "fn":
        task = (
            "Tipo de aserción indicado: **Falso Negativo (demasiado débil)**.\n"
            "Responde ÚNICAMENTE indicando el tipo de aserción y generando un **mutante** concreto del código Java "
            "que introduzca un bug semántico tal que esta aserción NO pueda matarlo (el mutante sobrevive).\n"
            "Muestra ÚNICAMENTE el método donde ocurre el cambio en un bloque `diff` (con `-` en la línea original y `+` en la línea mutada, sin encabezados de git ni la clase completa).\n"
            f"Si detectas que la aserción no puede ser refinada (no existe mutante no equivalente que sobreviva), responde ÚNICAMENTE:\n{NON_REFINABLE_RESULT}\n"
            "No agregues explicaciones adicionales, tests ni propuestas de refinamiento."
        )
    else:
        task = (
            "Determina el resultado bajo el enfoque OASIs y responde ÚNICAMENTE con el caso que corresponda (nunca combines casos):\n"
            "- Si es **Falso Positivo (demasiado fuerte)**: indica únicamente ese tipo y genera un test en **JUnit 4** "
            "(con aserciones de JUnit 4 `org.junit.Assert.*` o de Hamcrest para JUnit 4 "
            "`org.hamcrest.MatcherAssert.assertThat` / `org.hamcrest.Matchers.*`) que ejecute comportamiento válido y viole la aserción, "
            "sin comentarios salvo que sean estrictamente necesarios (nunca comentarios que expliquen por qué falla la aserción).\n"
            "- Si es **Falso Negativo (demasiado débil)**: indica únicamente ese tipo y genera un **mutante** concreto del código Java "
            "que introduzca un bug semántico que la aserción no pueda matar, mostrando ÚNICAMENTE el método donde ocurre el cambio en un bloque `diff` "
            "(con `-` en la línea original y `+` en la línea mutada, sin encabezados de git ni la clase completa).\n"
            f"- Si la aserción **no puede ser refinada**: responde ÚNICAMENTE con la línea `{NON_REFINABLE_RESULT}` (sin código ni explicaciones).\n"
            "No agregues explicaciones adicionales ni propongas una aserción refinada."
        )

    return (
        f"### Código Fuente del Programa:\n```java\n{source_code}\n```\n\n"
        f"### Aserción a evaluar:\n`{assertion}`\n\n"
        f"### Tarea solicitada:\n{task}"
    )


def build_session_filepath(
    output_dir: Path,
    source_path: Path,
    mode: str,
    now: Optional[datetime] = None,
) -> Path:
    """
    Construye una ruta única de archivo Markdown para una sesión dentro de `output_dir`.
    """
    dt = now or datetime.now()
    ts = dt.strftime("%Y%m%d_%H%M%S")
    safe_stem = (
        "".join(
            ch if ch.isalnum() or ch in ("-", "_") else "_"
            for ch in source_path.stem
        )
        or "session"
    )
    base_name = f"{ts}_{safe_stem}_{mode}"
    candidate = output_dir / f"{base_name}.md"
    counter = 2
    while candidate.exists():
        candidate = output_dir / f"{base_name}_{counter}.md"
        counter += 1
    return candidate


def save_conversation_markdown(
    output_dir: Path,
    source_path: Path,
    assertion: str,
    mode: str,
    model: str,
    messages: List[Dict],
    decision: Optional[str],
) -> Path:
    """
    Crea un archivo Markdown nuevo por sesión dentro de `output_dir` y devuelve su ruta.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now()
    output_file = build_session_filepath(output_dir, source_path, mode, now=now)

    timestamp = now.strftime("%Y-%m-%d %H:%M:%S")
    mode_labels = {
        "fp": "Falso Positivo (`fp`)",
        "fn": "Falso Negativo (`fn`)",
        "auto": "Automático (`auto`)",
    }
    mode_str = mode_labels.get(mode, f"`{mode}`")

    if decision is None:
        decision_str = "Sin decisión (Saltada)"
    elif decision == "DESCARTADA":
        decision_str = "Descartada (`DESCARTADA`)"
    elif decision == assertion:
        decision_str = f"Aceptada sin cambios: `{decision}`"
    else:
        decision_str = f"Aceptada / Refinada: `{decision}`"

    lines: List[str] = [
        "# Conversación OASIs-LLM\n",
        f"## [{timestamp}] Aserción: `{assertion}`\n",
        f"- **Archivo fuente:** `{source_path}`",
        f"- **Modo de análisis:** {mode_str}",
        f"- **Modelo:** `{model}`",
        f"- **Decisión final:** {decision_str}\n",
    ]

    assistant_turn = 0
    user_followup = 0

    for idx, msg in enumerate(messages):
        role = msg.get("role")
        content = (msg.get("content") or "").strip()

        if role == "system":
            continue
        elif role == "user" and idx == 1:
            lines.append("### Prompt Inicial")
            lines.append("<details>")
            lines.append(
                "<summary>Ver prompt inicial enviado (incluye código fuente)</summary>\n"
            )
            lines.append(content)
            lines.append("\n</details>\n")
        elif role == "user":
            user_followup += 1
            lines.append(f"### Usuario (Repregunta {user_followup})\n")
            lines.append(f"{content}\n")
        elif role == "assistant":
            assistant_turn += 1
            lines.append(f"### OASIs-LLM (Turno {assistant_turn})\n")
            lines.append(f"{content or '(Sin contenido)'}\n")

    with output_file.open("w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    return output_file


def is_non_refinable_response(content: str) -> bool:
    """
    Detecta si el modelo indicó que la aserción no puede ser refinada.
    """
    in_code_block = False
    for line in content.splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code_block = not in_code_block
            continue
        if in_code_block:
            continue
        normalized = (
            stripped.lower()
            .replace("*", "")
            .replace("`", "")
            .replace("ó", "o")
            .replace("á", "a")
            .replace("é", "e")
            .replace("í", "i")
            .replace("ú", "u")
        )
        if "la asercion no puede ser refinada" in normalized:
            return True
    return False


def format_feedback_for_terminal(content: str) -> str:
    """
    Colorea en rojo ('-') y verde ('+') las líneas dentro de bloques ```diff
    cuando la salida es una terminal interactiva (TTY).
    """
    if not sys.stdout.isatty():
        return content

    red = "\033[31m"
    green = "\033[32m"
    reset = "\033[0m"

    formatted_lines: List[str] = []
    in_diff_block = False

    for line in content.splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            if not in_diff_block and stripped.lower() == "```diff":
                in_diff_block = True
            elif in_diff_block:
                in_diff_block = False
            formatted_lines.append(line)
            continue

        if in_diff_block:
            if line.startswith("-"):
                formatted_lines.append(f"{red}{line}{reset}")
            elif line.startswith("+"):
                formatted_lines.append(f"{green}{line}{reset}")
            else:
                formatted_lines.append(line)
        else:
            formatted_lines.append(line)

    return "\n".join(formatted_lines)


def interactive_refinement_loop(
    source_code: str,
    assertion: str,
    mode: str,
    model: str,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    source_path: Path = Path("SortedList.java"),
) -> Optional[str]:
    """
    Inicia la sesión interactiva con el LLM para una aserción y permite al usuario
    hacer repreguntas o definir la aserción refinada final.
    Al finalizar la sesión, guarda la conversación en un archivo Markdown nuevo dentro de `output_dir`.
    """
    messages: List[Dict] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": build_initial_prompt(source_code, assertion, mode),
        },
    ]
    decision: Optional[str] = None

    try:
        while True:
            print("\nConsultando al modelo (con reasoning activado)...")
            try:
                assistant_msg = call_llm(messages, model=model)
            except Exception as e:
                print(f"Error al consultar la API: {e}")
                return None

            # Preservar el mensaje del asistente junto con reasoning_details sin modificar
            preserved_msg = {
                "role": "assistant",
                "content": assistant_msg.get("content"),
            }
            if (
                "reasoning_details" in assistant_msg
                and assistant_msg["reasoning_details"] is not None
            ):
                preserved_msg["reasoning_details"] = assistant_msg.get(
                    "reasoning_details"
                )

            messages.append(preserved_msg)

            print("\n" + "=" * 75)
            print("FEEDBACK DE OASIs-LLM:")
            print("=" * 75)
            feedback_content = assistant_msg.get("content") or "(Sin contenido)"
            print(format_feedback_for_terminal(feedback_content))
            print("=" * 75)

            if is_non_refinable_response(feedback_content):
                print(
                    "\nEl modelo indicó que la aserción no puede ser refinada (no se permiten repreguntas)."
                )
                while True:
                    print("\nOpciones (Decisión del usuario):")
                    print("  [a] Aceptar la aserción actual")
                    print("  [d] Descartar la aserción (marcar como eliminada)")
                    print("  [s] Saltar / volver al menú principal")

                    choice = input("\nSeleccione una opción [a/d/s]: ").strip().lower()

                    if choice == "a":
                        print(f"Aserción aceptada: {assertion}")
                        decision = assertion
                        return assertion
                    elif choice == "d":
                        print("Aserción descartada por el usuario.")
                        decision = "DESCARTADA"
                        return "DESCARTADA"
                    elif choice == "s":
                        return None
                    elif choice == "r":
                        print(
                            "No se puede repreguntar cuando la aserción no puede ser refinada."
                        )
                    else:
                        print("Opción no válida. Elegí entre [a/d/s].")

            print("\nOpciones de refinamiento (Decisión del usuario):")
            print("  [r] Repreguntar / pedir otro test o mutante al modelo")
            print("  [a] Aceptar / escribir la versión refinada final de la aserción")
            print("  [d] Descartar la aserción (marcar como eliminada)")
            print("  [s] Saltar / volver al menú principal")

            choice = input("\nSeleccione una opción [r/a/d/s]: ").strip().lower()

            if choice == "r":
                follow_up = input("Tu consulta para el LLM: ").strip()
                if follow_up:
                    messages.append({"role": "user", "content": follow_up})
            elif choice == "a":
                refined = input("Ingresá la aserción refinada final: ").strip()
                if refined:
                    print(f"Aserción refinada registrada: {refined}")
                    decision = refined
                    return refined
            elif choice == "d":
                print("Aserción descartada por el usuario.")
                decision = "DESCARTADA"
                return "DESCARTADA"
            elif choice == "s":
                return None
            else:
                print("Opción no válida. Volviendo al menú.")
                return None
    finally:
        if any(m.get("role") == "assistant" for m in messages):
            try:
                saved_file = save_conversation_markdown(
                    output_dir=output_dir,
                    source_path=source_path,
                    assertion=assertion,
                    mode=mode,
                    model=model,
                    messages=messages,
                    decision=decision,
                )
                print(f"Conversación guardada en '{saved_file}'.")
            except Exception as exc:
                print(
                    f"Advertencia: No se pudo guardar el registro en '{output_dir}': {exc}"
                )


def main():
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

    global API_KEY
    API_KEY = resolve_api_key(args.api_key)

    if not args.source.exists():
        print(f"Error: No se encontró el código fuente en '{args.source}'.")
        print("Indicá la ruta correcta con: python3 oasis_llm.py -s ruta/a/Clase.java")
        sys.exit(1)

    source_code = args.source.read_text(encoding="utf-8")
    refined_decisions: List[Tuple[str, str]] = []

    # Modo 1: Aserción única pasada por CLI (-a)
    if args.assertion:
        result = interactive_refinement_loop(
            source_code=source_code,
            assertion=args.assertion,
            mode=args.mode,
            model=args.model,
            output_dir=args.output,
            source_path=args.source,
        )
        if result:
            refined_decisions.append((args.assertion, result))
        sys.exit(0)

    # Modo 2: Menú interactivo
    while True:
        print("\n" + "#" * 75)
        print(" OASIs-LLM: Refinamiento Interactivo de Oráculos")
        print("#" * 75)
        print(f" Programa cargado : {args.source}")
        print(f" Carpeta MD       : {args.output}")
        print("-" * 75)

        print("\nAcciones:")
        print("  [e] Evaluar una aserción")
        print("  [v] Ver resumen de decisiones de refinamiento tomadas")
        print("  [q] Salir")

        sel = input("\nElegí una opción: ").strip().lower()

        if sel == "q":
            break
        elif sel == "v":
            print("\n=== Resumen de Decisiones del Usuario ===")
            if not refined_decisions:
                print("Aún no se registraron refinamientos.")
            for orig, final in refined_decisions:
                print(f" - Original : {orig}\n   Decisión : {final}\n")
        elif sel == "e":
            custom_assertion = input("Ingresá la aserción a evaluar: ").strip()
            if not custom_assertion:
                continue
            tipo = (
                input(
                    "¿Es Falso Positivo (fuerte) [fp], Falso Negativo (débil) [fn] o Auto [auto]? [fp/fn/auto]: "
                )
                .strip()
                .lower()
            )
            if tipo not in ("fp", "fn", "auto"):
                tipo = "auto"
            res = interactive_refinement_loop(
                source_code=source_code,
                assertion=custom_assertion,
                mode=tipo,
                model=args.model,
                output_dir=args.output,
                source_path=args.source,
            )
            if res:
                refined_decisions.append((custom_assertion, res))
        else:
            print("Error: Opción no reconocida.")


if __name__ == "__main__":
    main()
