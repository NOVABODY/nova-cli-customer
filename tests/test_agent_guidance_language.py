"""Agent-authored guidance has one language; localized record/UI data is separate."""

import ast
import re
from pathlib import Path

TRANSLATED_GUIDANCE = re.compile(
    r" / (?:Usa|Use un|Consulta|Consulte|Comprueba|Lee|Las? |Los? |El |Este |Esta |Un |Una |"
    r"No |Se |Si |Solo |Para |Añad|Acepta|Activa|Aprueba|Asigna|Cambia|Carga|Completa|Confirma|"
    r"Crea|Después|Envía|Es |Espera|Guarda|Haz|Indica|Informa|Inicia|Introduce|Marca|Muestra|"
    r"Omite|Registra|Rechaza|Requiere|Retira|Selecciona|Trata|Vuelve|Biblioteca|Novedades|Promociones|"
    r"Factura|Enlace|Datos|Identidad|Acceso|Límite|Opciones|Campos|Motivo|Punto|ID de|"
    r"máximo|no válido|revisión|cambia el|se resuelve|Puntuación)"
    r"|Resume cada resultado en el idioma del usuario"
    r"|Consulte los registros permitidos del cliente|Usa true (?:solo|para incluir)"
    r"|(?m:^\s*(?:Acepta una orden|Lee un PDF|Las conexiones delegadas|Registra la entrada)\b)"
)


def test_agent_guidance_has_no_duplicate_spanish_translation():
    source_root = Path(__file__).resolve().parents[1] / "src"
    failures = []
    for path in sorted(source_root.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text())):
            if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                    and TRANSLATED_GUIDANCE.search(node.value)):
                failures.append(f"{path.relative_to(source_root)}:{node.lineno}")
    assert not failures, "Write agent guidance once in English: " + ", ".join(failures)
