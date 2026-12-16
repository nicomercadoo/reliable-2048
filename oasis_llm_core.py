"""
OASIs-LLM core: lógica de la herramienta (prompts, llamada a OpenRouter,
detección de "no refinable", estado de sesión y guardado en Markdown).
No hace I/O de terminal; la interfaz vive en oasis_llm.py.
"""

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import requests


class MissingApiKeyError(RuntimeError):
    """No se encontró la API key en ninguna de las fuentes soportadas."""


def resolve_api_key(cli_key: Optional[str] = None) -> str:
    """Prioridad: argumento --api-key > variable OPENROUTER_API_KEY > api_key.py"""
    key = cli_key or os.environ.get("OPENROUTER_API_KEY")
    if key:
        return key
    try:
        from api_key import API_KEY as file_key
    except ImportError:
        raise MissingApiKeyError(
            "No se encontró API key: usá --api-key, la variable OPENROUTER_API_KEY "
            "o creá api_key.py con API_KEY = '...'"
        ) from None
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


def call_llm(
    messages: List[Dict], model: str = DEFAULT_MODEL, api_key: Optional[str] = None
) -> Dict:
    """
    Realiza la consulta a OpenRouter preservando reasoning_details.
    """
    headers = {
        "Authorization": f"Bearer {api_key}",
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


def build_task(mode: str) -> str:
    """Texto de la tarea solicitada al modelo según el modo de análisis."""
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

    return task


def build_initial_prompt(
    source_code: str,
    assertion: str,
    mode: str,
) -> str:
    return (
        f"### Código Fuente del Programa:\n```java\n{source_code}\n```\n\n"
        f"### Aserción a evaluar:\n`{assertion}`\n\n"
        f"### Tarea solicitada:\n{build_task(mode)}"
    )


def build_refinement_prompt(assertion: str, mode: str) -> str:
    """Prompt de una iteración posterior: evalúa la versión refinada de la aserción."""
    return (
        f"### Aserción refinada a evaluar:\n`{assertion}`\n\n"
        f"### Tarea solicitada:\n{build_task(mode)}"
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
    versions: Optional[List[str]] = None,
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
    elif decision == assertion:
        decision_str = f"No refinable sin cambios: `{decision}`"
    else:
        decision_str = f"Refinada (no refinable): `{decision}`"

    lines: List[str] = [
        "# Conversación OASIs-LLM\n",
        f"## [{timestamp}] Aserción: `{assertion}`\n",
        f"- **Archivo fuente:** `{source_path}`",
        f"- **Modo de análisis:** {mode_str}",
        f"- **Modelo:** `{model}`",
        f"- **Decisión final:** {decision_str}\n",
    ]

    if versions:
        lines.append("### Historial de versiones")
        for n, version in enumerate(versions, start=1):
            lines.append(f"{n}. `{version}`")
        lines.append("")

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
            lines.append(f"### Usuario (Refinamiento {user_followup})\n")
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


class OasisSession:
    """Estado de una sesión de refinamiento para una aserción."""

    def __init__(
        self,
        source_code: str,
        assertion: str,
        mode: str,
        model: str,
        source_path: Path,
        api_key: Optional[str] = None,
    ):
        self.mode = mode
        self.model = model
        self.source_path = source_path
        self.api_key = api_key
        self.original = assertion
        self.current = assertion
        self.versions: List[str] = [assertion]
        self.decision: Optional[str] = None
        self.messages: List[Dict] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": build_initial_prompt(source_code, assertion, mode),
            },
        ]

    def fetch(self) -> Dict:
        """Llama al modelo con el historial actual sin modificar el estado.

        Es seguro ejecutarlo en un hilo aparte (la interfaz lo usa para mostrar
        un spinner); el resultado se registra con `record`.
        """
        return call_llm(list(self.messages), model=self.model, api_key=self.api_key)

    def record(self, assistant_msg: Dict) -> str:
        """Agrega la respuesta del modelo al historial y devuelve su contenido."""
        # Preservar el mensaje del asistente junto con reasoning_details sin modificar
        preserved_msg = {"role": "assistant", "content": assistant_msg.get("content")}
        if assistant_msg.get("reasoning_details") is not None:
            preserved_msg["reasoning_details"] = assistant_msg["reasoning_details"]
        self.messages.append(preserved_msg)
        return assistant_msg.get("content") or "(Sin contenido)"

    def query(self) -> str:
        """Consulta al modelo y registra la respuesta; devuelve su contenido."""
        return self.record(self.fetch())

    @staticmethod
    def is_final(content: str) -> bool:
        return is_non_refinable_response(content)

    def refine(self, new_assertion: str) -> None:
        """Registra una nueva versión de la aserción para la próxima consulta."""
        self.current = new_assertion
        self.versions.append(new_assertion)
        self.messages.append(
            {
                "role": "user",
                "content": build_refinement_prompt(new_assertion, self.mode),
            }
        )

    def accept(self) -> None:
        """Deja la última versión como decisión final."""
        self.decision = self.current

    def save(self, output_dir: Path) -> Optional[Path]:
        """Guarda la conversación en Markdown si el modelo respondió al menos una vez."""
        if not any(m.get("role") == "assistant" for m in self.messages):
            return None
        return save_conversation_markdown(
            output_dir=output_dir,
            source_path=self.source_path,
            assertion=self.original,
            mode=self.mode,
            model=self.model,
            messages=self.messages,
            decision=self.decision,
            versions=self.versions,
        )
