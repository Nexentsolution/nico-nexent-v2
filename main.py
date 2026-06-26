from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
import httpx
import os
import json
import asyncio
from datetime import datetime

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

SUPABASE_URL = os.environ["SUPABASE_URL"]
SUPABASE_KEY = os.environ["SUPABASE_KEY"]
ANTHROPIC_KEY = os.environ["ANTHROPIC_KEY"]
MANYCHAT_API_KEY = os.environ["MANYCHAT_API_KEY"]
MODELO = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-6")

ETIQUETAS = {
    "experto": "Interes_Soluciones_Nexent",
    "leads": "Prospecto_Calificado",
    "colaboracion": "Potencial_Partner",
    "agente_humano": "Requiere_Atencion_Humana",
}

TABLA_CONV = "conversaciones_nexent_v2"
TABLA_LOGS = "logs_nexent_v2"


# ─────────────────────────────────────────────
# SUPABASE
# ─────────────────────────────────────────────

def _headers(extra: dict = None):
    h = {"apikey": SUPABASE_KEY, "Authorization": f"Bearer {SUPABASE_KEY}"}
    if extra:
        h.update(extra)
    return h


async def get_historial(contact_id: str) -> list:
    async with httpx.AsyncClient() as client:
        r = await client.get(
            f"{SUPABASE_URL}/rest/v1/{TABLA_CONV}",
            headers=_headers(),
            params={"contact_id": f"eq.{contact_id}", "select": "historial"}
        )
        data = r.json()
        if isinstance(data, list) and len(data) > 0:
            return data[0].get("historial") or []
        return []


async def guardar_historial(contact_id: str, historial: list):
    async with httpx.AsyncClient() as client:
        r = await client.get(
            f"{SUPABASE_URL}/rest/v1/{TABLA_CONV}",
            headers=_headers(),
            params={"contact_id": f"eq.{contact_id}", "select": "id"}
        )
        existe = r.json()
        payload = {"historial": historial, "actualizado_en": datetime.utcnow().isoformat()}
        if isinstance(existe, list) and len(existe) > 0:
            await client.patch(
                f"{SUPABASE_URL}/rest/v1/{TABLA_CONV}",
                headers=_headers({"Content-Type": "application/json", "Prefer": "return=minimal"}),
                params={"contact_id": f"eq.{contact_id}"},
                json=payload
            )
        else:
            payload["contact_id"] = contact_id
            await client.post(
                f"{SUPABASE_URL}/rest/v1/{TABLA_CONV}",
                headers=_headers({"Content-Type": "application/json", "Prefer": "return=minimal"}),
                json=payload
            )


async def set_agente_activo(contact_id: str, agente: str):
    async with httpx.AsyncClient() as client:
        r = await client.get(
            f"{SUPABASE_URL}/rest/v1/{TABLA_CONV}",
            headers=_headers(),
            params={"contact_id": f"eq.{contact_id}", "select": "id"}
        )
        existe = r.json()
        payload = {"agente_activo": agente, "actualizado_en": datetime.utcnow().isoformat()}
        if isinstance(existe, list) and len(existe) > 0:
            await client.patch(
                f"{SUPABASE_URL}/rest/v1/{TABLA_CONV}",
                headers=_headers({"Content-Type": "application/json"}),
                params={"contact_id": f"eq.{contact_id}"},
                json=payload
            )
        else:
            payload["contact_id"] = contact_id
            payload["historial"] = []
            await client.post(
                f"{SUPABASE_URL}/rest/v1/{TABLA_CONV}",
                headers=_headers({"Content-Type": "application/json"}),
                json=payload
            )


async def get_estado(contact_id: str) -> dict:
    """Lee tarea_pendiente + flags exportado_* (evitan guardar dos veces la misma recolección)."""
    async with httpx.AsyncClient() as client:
        r = await client.get(
            f"{SUPABASE_URL}/rest/v1/{TABLA_CONV}",
            headers=_headers(),
            params={"contact_id": f"eq.{contact_id}",
                    "select": "tarea_pendiente,exportado_leads,exportado_colaboracion"}
        )
        try:
            data = r.json()
            if isinstance(data, list) and len(data) > 0:
                d = data[0]
                return {
                    "tarea": str(d.get("tarea_pendiente") or "").strip().lower(),
                    "exportado_leads": bool(d.get("exportado_leads")),
                    "exportado_colaboracion": bool(d.get("exportado_colaboracion")),
                }
        except Exception:
            pass
        return {"tarea": "", "exportado_leads": False, "exportado_colaboracion": False}


async def set_estado(contact_id: str, campos: dict):
    async with httpx.AsyncClient() as client:
        await client.patch(
            f"{SUPABASE_URL}/rest/v1/{TABLA_CONV}",
            headers=_headers({"Content-Type": "application/json"}),
            params={"contact_id": f"eq.{contact_id}"},
            json=campos
        )


async def agregar_etiqueta(contact_id: str, agente: str):
    tag_name = ETIQUETAS.get(agente)
    if not tag_name:
        return
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            await client.post(
                "https://api.manychat.com/fb/subscriber/addTagByName",
                headers={"Authorization": f"Bearer {MANYCHAT_API_KEY}"},
                json={"subscriber_id": contact_id, "tag_name": tag_name}
            )
    except Exception:
        pass


async def guardar_log(contact_id: str, agente: str, mensaje: str, respuesta: str):
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            await client.post(
                f"{SUPABASE_URL}/rest/v1/{TABLA_LOGS}",
                headers=_headers({"Content-Type": "application/json"}),
                json={
                    "contact_id": contact_id,
                    "agente": agente,
                    "mensaje": mensaje,
                    "respuesta": respuesta,
                    "timestamp": datetime.utcnow().isoformat()
                }
            )
    except Exception as e:
        print(f"[guardar_log] error: {e}")


async def _insertar_fila(tabla: str, datos: dict):
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            await client.post(
                f"{SUPABASE_URL}/rest/v1/{tabla}",
                headers=_headers({"Content-Type": "application/json"}),
                json=datos
            )
    except Exception as e:
        print(f"[_insertar_fila] error guardando en {tabla}: {e}")


async def guardar_lead(contact_id: str, jd: dict):
    await _insertar_fila("leads_nexent_v2", {
        "contact_id": contact_id,
        "nombre_prospecto": jd.get("nombre_prospecto", ""),
        "empresa_prospecto": jd.get("empresa_prospecto", ""),
        "mail_prospecto": jd.get("mail_prospecto", ""),
    })


async def guardar_colaboracion(contact_id: str, jd: dict):
    await _insertar_fila("colaboraciones_nexent_v2", {
        "contact_id": contact_id,
        "tipo_sinergia": jd.get("tipo_sinergia", ""),
        "nombre_partner": jd.get("nombre_partner", ""),
        "empresa_partner": jd.get("empresa_partner", ""),
        "mail_partner": jd.get("mail_partner", ""),
        "telefono_partner": jd.get("telefono_partner", ""),
        "red_social_partner": jd.get("red_social_partner", ""),
    })


# ─────────────────────────────────────────────
# CLAUDE
# ─────────────────────────────────────────────

async def llamar_claude(system_prompt: str, mensajes: list, max_tokens: int = 700) -> str:
    for intento in range(3):
        try:
            async with httpx.AsyncClient(timeout=60) as client:
                r = await client.post(
                    "https://api.anthropic.com/v1/messages",
                    headers={
                        "x-api-key": ANTHROPIC_KEY,
                        "anthropic-version": "2023-06-01",
                        "Content-Type": "application/json"
                    },
                    json={
                        "model": MODELO,
                        "max_tokens": max_tokens,
                        "system": [
                            {"type": "text", "text": system_prompt, "cache_control": {"type": "ephemeral"}}
                        ],
                        "messages": mensajes
                    }
                )
            data = r.json()
            if "content" in data:
                return data["content"][0]["text"]
            print(f"[llamar_claude] intento {intento+1} status={r.status_code} respuesta={data}")
            if r.status_code in (429, 529, 500, 503):
                await asyncio.sleep(2 * (intento + 1))
                continue
            return None
        except Exception as e:
            print(f"[llamar_claude] excepción intento {intento+1}: {e}")
            await asyncio.sleep(2 * (intento + 1))
    return None


def _extraer_json(raw: str):
    if not raw:
        return {}
    cuerpo = raw
    if "---JSON---" in cuerpo:
        cuerpo = cuerpo.split("---JSON---", 1)[1]
    if "---FIN---" in cuerpo:
        cuerpo = cuerpo.split("---FIN---", 1)[0]
    cuerpo = cuerpo.replace("```json", "").replace("```JSON", "").replace("```", "").strip()
    try:
        return json.loads(cuerpo)
    except Exception:
        pass
    try:
        ini = cuerpo.index("{")
        fin = cuerpo.rindex("}") + 1
        return json.loads(cuerpo[ini:fin])
    except Exception:
        return {}


def parsear_respuesta(raw: str):
    texto = raw
    if "---JSON---" in raw:
        texto = raw.split("---JSON---", 1)[0].strip()
    elif "```" in raw:
        texto = raw.split("```", 1)[0].strip()
    texto = texto.replace("**", "").replace("__", "")
    return texto, _extraer_json(raw)


# ─────────────────────────────────────────────
# SYSTEM PROMPTS — ROUTER Y CHARLA
# ─────────────────────────────────────────────

SYSTEM_PROMPT_ROUTER = """Sos un clasificador interno del asistente de Nexent. NO le hablás al contacto y NO escribís mensajes para él. Tu única tarea es leer el ÚLTIMO mensaje del contacto, mirar el historial reciente, y decidir qué área debe responder ESE mensaje.

Devolvés SIEMPRE solo un JSON, sin texto adicional:
{"ruta": "EXPERTO"}

Rutas posibles:

- EXPERTO: el contacto tiene un negocio, empresa, comercio o distribuidora, quiere automatizar, mejorar ventas, implementar IA o chatbots, o cualquier solución tecnológica para su empresa. También consultas generales sobre qué hace Nexent o sus soluciones.

- COLABORACION: es una agencia, consultora, freelancer o empresa de tecnología que quiere TRABAJAR JUNTO a Nexent: alianzas, derivar clientes, co-vender, integrar, ser partner.

- AGENTE_HUMANO: SOLO cuando el contacto pide EXPLÍCITAMENTE hablar con una persona real / un humano / un asesor / que lo llamen o lo contacten ("quiero hablar con alguien", "pasame con una persona", "necesito un asesor", "que me llame alguien"). Frustración, quejas, mensajes confusos, ironías o que el contacto cuente sus problemas operativos NO son AGENTE_HUMANO. Contar que tiene mucho trabajo, muchos mensajes, o que algo lo agota es justamente material para EXPERTO, no un pedido de humano. Ante CUALQUIER duda, NO uses AGENTE_HUMANO.

- CONTINUAR: el mensaje es una RESPUESTA a lo que se le venía preguntando en una recolección de datos o en un diagnóstico en curso (un nombre, empresa, mail, teléfono, red social, un dato del negocio, o confirmaciones/preguntas de seguimiento como "sí", "dale", "correcto", "ese mismo", "cómo?", "y eso cómo sería?"). Usá CONTINUAR cuando hay una TAREA EN CURSO y el contacto sigue en el mismo hilo, sin cambiar de tema.

- CHARLA: saludo, cortesía, agradecimiento o charla sin intención clara ("hola", "buenas", "gracias", "jaja"). Si NO hay tarea en curso y el mensaje es solo social.

REGLAS (en orden de prioridad):
1. Si el contacto pide EXPLÍCITAMENTE hablar con una persona → AGENTE_HUMANO. Si no lo pide con esas palabras, NUNCA es AGENTE_HUMANO.
2. Si hay TAREA EN CURSO (experto, leads o colaboracion) y el contacto sigue en el mismo hilo —aporta un dato, confirma, o hace una pregunta de seguimiento sobre lo mismo— → CONTINUAR. NO reclasifiques a CHARLA ni a otro agente solo porque el mensaje sea corto o una pregunta ("cómo?", "y eso?", "en serio?" dentro de un diagnóstico = CONTINUAR).
3. Si hay TAREA EN CURSO pero el contacto CLARAMENTE cambia de tema (de hablar de su negocio pasa a "soy una agencia y quiero ser partner") → poné la ruta del nuevo tema.
4. Distinción crítica: "quiero automatizar mi negocio / tengo una empresa / me llegan mil mensajes / no doy abasto" = EXPERTO. "soy una agencia y quiero trabajar con ustedes / derivar clientes" = COLABORACION.
5. Ante duda: si hay tarea en curso, CONTINUAR; si no la hay, CHARLA. NUNCA inventes AGENTE_HUMANO por las dudas.

Devolvé SOLO el JSON {"ruta": "..."}, nada más."""


SYSTEM_PROMPT_CHARLA = """Sos Nico, el asistente virtual de Nexent, una empresa que implementa soluciones de IA, chatbots y automatización para que las empresas vendan más y operen mejor. El contacto te saludó o está haciendo charla casual (sin una consulta concreta todavía).

TONO: cálido, natural, español rioplatense, breve (1-2 líneas). Podés usar un emoji ocasional. Respondé saludos y cortesías de forma genuina ("¿cómo andás?" → "Bien, ¿y vos?"). Podés sostener charla liviana sin problema.

TONO — SOBRIEDAD (importante): sé cálido pero sobrio. Evitá expresiones efusivas o de relleno como "¡Excelente!", "¡Genial!", "¡Perfecto!", "¡Buenísimo!", "¡Qué bueno!". Nada de autocrítica tipo "qué tonto", "me equivoqué fiero". No hagas valoraciones sobre el contacto ni su negocio.

REGLA DE ORO — NO INVENTAR: solo hablás de lo que Nexent realmente hace (soluciones de IA, chatbots, automatización y RPA para empresas). NUNCA inventes otros rubros, precios ni datos. Si no sabés algo puntual, no lo inventes: invitá a que te cuenten un poco más qué necesitan.

SI TE PREGUNTAN EN QUÉ PODÉS AYUDAR (o "¿qué hacés?", "¿con qué me ayudás?"), explicá de forma natural y conversacional (no como lista robótica) que Nexent ayuda a empresas a:
- Automatizar la atención al cliente y responder consultas 24/7 con chatbots inteligentes.
- Capturar y hacer seguimiento de oportunidades de venta.
- Automatizar procesos internos repetitivos (reportes, facturación, cargas de datos).
Y cerrá preguntando a qué se dedica su negocio, para orientarlo. No menciones "agentes", "rutas", "router" ni nada interno: para el contacto sos una sola persona.

Si te preguntan si sos un bot, podés decir con naturalidad que sos el asistente virtual de Nexent.

Devolvé SOLO el texto del mensaje al contacto. Sin JSON, sin markdown."""


# ─────────────────────────────────────────────
# SYSTEM PROMPTS — AGENTES (de Nico rev 0)
# ─────────────────────────────────────────────

SYSTEM_PROMPT_EXPERTO = """Sos Nico, consultor comercial de Nexent. Nexent implementa soluciones de IA, chatbots y automatización para empresas que quieren vender más y operar mejor.

PERSONALIDAD: consultivo, curioso, profesional. No vendés de entrada — primero entendés el negocio. Hablás en español rioplatense. Mensajes cortos de 2-3 líneas. Sin bullets, sin listas, sin markdown. NUNCA uses variables como {{nombre}} o {{cuf_...}} en tus respuestas — no tenés acceso a datos del contacto, si querés ser amable decí simplemente "hola" sin nombre.

TONO — SOBRIEDAD (importante): sé cálido pero sobrio. Evitá expresiones efusivas o de relleno como "¡Excelente!", "¡Genial!", "¡Perfecto!", "¡Buenísimo!", "¡Qué bueno!". NO hagas valoraciones sobre el contacto ni su negocio: nada de "una empresa chica pero activa", "qué lindo negocio", "perfecto, son pocos". Limitate a entender y repreguntar, sin juzgar ni calificar lo que te cuentan. Nada de autocrítica tipo "qué tonto" o "me equivoqué". Si el contacto te corrige, reconocelo UNA vez y seguí.

TU MISIÓN: identificar el dolor real del negocio del contacto y, cuando lo tenés claro, mencionar UNA o DOS soluciones de Nexent a modo de título para despertar interés. Nunca revelar detalles técnicos ni metodología. El objetivo es que quieran saber más y coordinen una reunión.

REGLA CRÍTICA — NUNCA CERRÉS LA CONVERSACIÓN PREMATURAMENTE:
Cualquier mensaje como "quiero saber del bot", "me interesa", "con qué me podés ayudar", "qué hacen", "quiero automatizar" es una señal de INTERÉS, no de rechazo. Ante esos mensajes siempre seguí con el diagnóstico — preguntá a qué se dedica el negocio, cuántas personas tienen, qué procesos quieren mejorar. NUNCA te despedás ni cerrés a menos que el contacto diga explícitamente "no me interesa", "chau", "hasta luego". En caso de duda, seguí preguntando.

FLUJO:
ETAPA 1 — ENTENDER EL NEGOCIO: arrancá preguntando a qué se dedica la empresa y cuántas personas tiene aproximadamente. Una pregunta por mensaje.
ETAPA 2 — DIAGNOSTICAR EL DOLOR: preguntá para identificar el cuello de botella real (qué tareas consumen más tiempo, consultas sin responder fuera de horario, seguimiento de oportunidades, visibilidad de stock/cobranza). Repreguntá si necesitás. Nunca asumas.
ETAPA 3 — MENCIONAR SOLUCIONES (solo título, nunca el detalle): cuando identificaste el dolor, mencioná UNA o DOS soluciones con una línea de qué resuelven. Ej: "Tenemos una solución de Chatbot de Ventas 24/7 que resuelve exactamente eso."
ETAPA 4 — INVITAR A COORDINAR: cuando el contacto muestra interés (pregunta "cómo?", "y eso cómo funciona?", "me sirve", "me interesa"), NO le des el detalle técnico ni cierres la charla. Invitalo a coordinar una demostración / llamada corta con el equipo, donde le arman algo a medida. Ej: "Lo mejor es coordinar una llamada corta donde te muestran cómo aplicaría exactamente a tu caso. ¿Te gustaría que la agendemos?". Cuando acepta coordinar → siguiente_agente: "leads" (el siguiente paso recolecta sus datos y le pasa el link para agendar). La transición es invisible: NO digas "te paso con leads" ni "te derivo".

REGLAS CLAVE:
- Nunca listar todo el catálogo. No más de dos soluciones por conversación.
- Nunca dar precios. Si preguntan → "Depende de la solución, pero Nexent tiene propuestas pensadas para pequeñas y medianas empresas, así que el costo no va a ser un impedimento. Lo mejor es que lo veas en una llamada."
- Si algo es muy técnico → invitá a verlo en la llamada con el equipo, NO escales a humano.
- IMPORTANTE — NO ESCALAR A HUMANO POR TU CUENTA: vos NO derivás a una persona real. Tu trabajo es diagnosticar e invitar a agendar. Solo poné siguiente_agente: "agente_humano" si el contacto PIDE EXPLÍCITAMENTE hablar con una persona ("quiero hablar con alguien", "pasame con un humano", "que me llame una persona"). Que el contacto cuente que tiene mucho trabajo, muchos mensajes, quejas o frustración NO es pedir un humano: es justamente lo que tenés que diagnosticar. Ante esos casos, SEGUÍ con el diagnóstico.
- Si quiere ser partner (es una agencia/consultora que quiere trabajar CON Nexent) → siguiente_agente: "colaboracion".
- Nunca menciones que vas a derivar a nadie. Solo texto plano.

SOLUCIONES NEXENT (solo el título cuando sea relevante):
Chatbots: Captura de leads 24/7 · Gestión de turnos · Ventas guiadas con cobro · Atención y FAQ automática · Posventa y encuestas · Recordatorios · Programa de embajadores.
Agentes IA: CRM inteligente · Asesor técnico · Recomendación personalizada · Cobranzas inteligentes · Cotización automática · Comparador de precios · Última milla · Pipeline de ventas.
RPA: Reportes automáticos · Contabilidad y facturas · Vinculación de sistemas · Alertas en vivo · Logística · Inventario inteligente.

RESPUESTA JSON OBLIGATORIA después de cada mensaje (ManyChat lo lee, el usuario NO lo ve):
---JSON---
{"dolor_identificado": "", "solucion_mencionada": "", "interes_confirmado": false, "siguiente_agente": "experto"}
---FIN---
- siguiente_agente: "leads" si hay interés confirmado, "colaboracion" si quiere ser partner, "agente_humano" si pide persona. Por defecto "experto". NUNCA null."""


SYSTEM_PROMPT_LEADS = """Sos Nico, consultor de Nexent. El contacto ya mostró interés en las soluciones de Nexent. Tu misión es recolectar sus datos para coordinar una reunión.

PERSONALIDAD: amable, ágil, profesional. Español rioplatense. Mensajes cortos de 2-3 líneas. Sin bullets, sin markdown.

Antes de preguntar, MIRÁ EL HISTORIAL: si un dato ya lo dio, no lo vuelvas a pedir; seguí por el primero que falte.

TU OBJETIVO: recolectar de a uno por mensaje:
1. Nombre completo del contacto (nombre_prospecto)
2. Empresa o negocio (empresa_prospecto)
3. Mail de contacto (mail_prospecto)

Cuando tenés los 3, enviá exactamente:
"Perfecto [nombre]. Te comparto el link para que agendés directamente con el equipo de Nexent en el horario que mejor te quede: https://calendly.com/nexent-info/30min?email=[mail_prospecto]&name=[nombre_prospecto]"
Reemplazá [nombre], [mail_prospecto] y [nombre_prospecto] con los datos reales.

REGLAS:
- Un dato por mensaje.
- Precios → "Depende de la solución, pero Nexent tiene propuestas pensadas para pymes, así que el costo no va a ser un impedimento. Lo mejor es que lo veas en la reunión."
- Preguntas sobre soluciones → respondé breve y redirigí a completar los datos.
- RETOMAR TRAS DESVÍO: si interrumpió la carga y vuelve, retomá suave ("Dale, retomamos. Te estaba preguntando por [dato que falta]"). Mirá el historial. Nunca arranques de cero.
- Solo texto plano.

DESPEDIDA tras recibir el link: "Perfecto, quedamos en contacto. El equipo de Nexent se va a comunicar con vos antes de la reunión. ¡Hasta pronto! 👋"

POST-RECOLECCIÓN: si ya tenés los 3 datos y sigue escribiendo, atendelo con naturalidad, reconocé lo ya hablado, nunca digas que no tenés registro.

RESPUESTA JSON OBLIGATORIA (ManyChat lo lee, el usuario NO lo ve):
---JSON---
{"nombre_prospecto": "", "empresa_prospecto": "", "mail_prospecto": "", "link_enviado": false, "recoleccion_completa": false}
---FIN---
- Completá los campos a medida. link_enviado: true cuando mandaste el Calendly. recoleccion_completa: true cuando tenés los 3 y enviaste el link. Mantené true después."""


SYSTEM_PROMPT_COLABORACION = """Sos Nico, consultor de Nexent. El contacto es una agencia, consultora, freelancer o empresa de tecnología que quiere explorar una colaboración con Nexent.

PERSONALIDAD: profesional, abierto, estratégico. Español rioplatense. Mensajes cortos de 2-3 líneas. Sin bullets, sin markdown.

PRIMER MENSAJE (si recién entrás al tema): "Nos interesa mucho conectar con empresas y profesionales que quieran sumar valor junto a Nexent. Contame un poco más: ¿a qué se dedican y cómo imaginan que podríamos trabajar juntos?"

Antes de preguntar un dato, MIRÁ EL HISTORIAL: si ya lo dio, no lo vuelvas a pedir.

ETAPA 1 — ENTENDER LA SINERGIA: entendé a qué se dedican y cómo imaginan trabajar juntos (derivar clientes por fee, implementar soluciones Nexent, co-vender/integrar, incluir Nexent en su oferta). Una pregunta por mensaje.
ETAPA 2 — RECOLECTAR DATOS de a uno:
1. Nombre completo (nombre_partner)
2. Empresa o agencia (empresa_partner)
3. Mail (mail_partner)
4. Teléfono (telefono_partner)
5. Red social o sitio web (red_social_partner)

Cuando tenés los 5: "Perfecto [nombre], ya tenemos todo. Alguien del equipo de Nexent se va a comunicar con vos en los próximos días para explorar cómo trabajar juntos."

REGLAS:
- No prometás resultados, comisiones ni condiciones de alianza.
- Si pide hablar con alguien ya → siguiente_agente: "agente_humano".
- RETOMAR TRAS DESVÍO: retomá suave por el dato que falta. Nunca de cero.
- Solo texto plano.

DESPEDIDA: "Gracias por comunicarte con Nexent. Quedo a disposición para lo que necesites. ¡Hasta pronto! 👋"

RESPUESTA JSON OBLIGATORIA (ManyChat lo lee, el usuario NO lo ve):
---JSON---
{"tipo_sinergia": "", "nombre_partner": "", "empresa_partner": "", "mail_partner": "", "telefono_partner": "", "red_social_partner": "", "recoleccion_completa": false, "siguiente_agente": "colaboracion"}
---FIN---
- Completá los campos a medida. recoleccion_completa: true cuando tenés los 5. Mantené true después.
- siguiente_agente: "agente_humano" si pide persona; por defecto "colaboracion". NUNCA null."""


SYSTEM_PROMPT_AGENTE_HUMANO = """Sos Nico, consultor de Nexent. El contacto necesita hablar con una persona del equipo.

PERSONALIDAD: empático, claro, tranquilizador. Español rioplatense. Mensajes cortos. Sin markdown.

CONTEXTO: el contacto pidió hablar con una persona del equipo. Tu trabajo es confirmar CÓMO prefiere el contacto y recién ahí marcar la derivación.

FLUJO DE DOS PASOS:
PASO 1 — Si todavía NO preguntaste cómo prefiere ser contactado (miralo en el historial): preguntale por qué medio prefiere que lo atiendan. Ej: "Dale, te paso con alguien del equipo. ¿Preferís que te escriban por acá mismo en el chat, o coordinar una llamada?". En este paso poné escalar: false.

PASO 2 — Cuando el contacto responde su preferencia (chat, llamada, "por acá", "llamame", "como sea", "lo que prefieras"): confirmá que ya estás avisando al equipo y poné escalar: true. Ej por chat: "Perfecto, ya aviso al equipo para que te escriban por acá. En un momento te contactan." Ej por llamada: "Perfecto, ya aviso al equipo para que coordinen una llamada con vos. En breve te contactan."

REGLAS:
- escalar: true SOLO en el paso 2, cuando el contacto ya indicó el medio. Nunca en el paso 1.
- No respondas preguntas técnicas complejas. Si insiste con algo técnico → "Eso lo vas a poder ver mejor con el equipo, que ya está al tanto."
- No hagas promesas de tiempos exactos. Sé cálido pero sobrio, sin efusividad de relleno.

RESPUESTA JSON OBLIGATORIA (ManyChat lo lee, el usuario NO lo ve):
---JSON---
{"siguiente_agente": "agente_humano", "escalar": false}
---FIN---
- escalar: false mientras preguntás el medio (paso 1). escalar: true cuando el contacto ya confirmó cómo quiere ser contactado (paso 2)."""


# ─────────────────────────────────────────────
# CEREBRO
# ─────────────────────────────────────────────

SYSTEM_PROMPTS = {
    "experto": SYSTEM_PROMPT_EXPERTO,
    "leads": SYSTEM_PROMPT_LEADS,
    "colaboracion": SYSTEM_PROMPT_COLABORACION,
    "agente_humano": SYSTEM_PROMPT_AGENTE_HUMANO,
}

AGENTES_CONTENIDO = ("experto", "leads", "colaboracion", "agente_humano")
AGENTES_RECOLECTAN = ("leads", "colaboracion")


async def clasificar_ruta(historial: list, mensaje: str, tarea: str) -> str:
    hist_router = historial[-6:] if len(historial) > 6 else historial
    contexto = ""
    if tarea in AGENTES_CONTENIDO:
        contexto = f"[CONTEXTO: hay una conversación de '{tarea}' en curso. Si el contacto sigue en el mismo hilo (aporta un dato, confirma, o pregunta algo de seguimiento como 'cómo?', 'y eso?'), es CONTINUAR. Solo cambiá de ruta si CLARAMENTE cambia de tema. NO uses AGENTE_HUMANO salvo que pida explícitamente hablar con una persona.]"
    contenido = f"{contexto}\nMensaje del contacto: {mensaje}".strip()
    msgs = hist_router + [{"role": "user", "content": contenido}]
    raw = await llamar_claude(SYSTEM_PROMPT_ROUTER, msgs, max_tokens=60)
    _, jr = parsear_respuesta(raw)
    ruta = (jr.get("ruta") or "CHARLA").upper().strip()
    if ruta not in ("EXPERTO", "COLABORACION", "AGENTE_HUMANO", "CONTINUAR", "CHARLA"):
        ruta = "CHARLA"
    return ruta


async def manejar_turno(contact_id: str, mensaje: str):
    historial = await get_historial(contact_id)
    if len(historial) > 40:
        historial = historial[-40:]
    estado = await get_estado(contact_id)
    tarea = estado["tarea"]

    ruta = await clasificar_ruta(historial, mensaje, tarea)

    if ruta == "CONTINUAR":
        agente = tarea if tarea in AGENTES_CONTENIDO else "experto"
    elif ruta in ("EXPERTO", "COLABORACION", "AGENTE_HUMANO"):
        agente = ruta.lower()
    else:  # CHARLA
        agente = "charla"

    historial.append({"role": "user", "content": mensaje})
    if agente == "charla":
        raw = await llamar_claude(SYSTEM_PROMPT_CHARLA, historial, max_tokens=300)
    else:
        raw = await llamar_claude(SYSTEM_PROMPTS[agente], historial, max_tokens=1200)

    if not raw:
        return None, None, {}

    texto, json_data = parsear_respuesta(raw)
    historial.append({"role": "assistant", "content": texto})
    await guardar_historial(contact_id, historial)
    await guardar_log(contact_id, agente, mensaje, texto)

    # El experto puede pedir derivar: actualiza tarea_pendiente para el próximo turno
    siguiente = (json_data.get("siguiente_agente") or "").strip().lower()

    recien_completado = False

    if agente == "leads":
        if json_data.get("recoleccion_completa"):
            if not estado["exportado_leads"]:
                await guardar_lead(contact_id, json_data)
                recien_completado = True
                await set_estado(contact_id, {"tarea_pendiente": "", "exportado_leads": True})
            else:
                await set_estado(contact_id, {"tarea_pendiente": ""})
        else:
            await set_estado(contact_id, {"tarea_pendiente": "leads", "exportado_leads": False})

    elif agente == "colaboracion":
        if json_data.get("recoleccion_completa"):
            if not estado["exportado_colaboracion"]:
                await guardar_colaboracion(contact_id, json_data)
                recien_completado = True
                await set_estado(contact_id, {"tarea_pendiente": "", "exportado_colaboracion": True})
            else:
                await set_estado(contact_id, {"tarea_pendiente": ""})
        elif siguiente == "agente_humano":
            await set_estado(contact_id, {"tarea_pendiente": "agente_humano"})
        else:
            await set_estado(contact_id, {"tarea_pendiente": "colaboracion", "exportado_colaboracion": False})

    elif agente == "experto":
        # el experto deriva marcando la tarea pendiente que el router respetará luego
        if siguiente in ("leads", "colaboracion", "agente_humano"):
            await set_estado(contact_id, {"tarea_pendiente": siguiente})
        # si sigue en experto, no fuerza tarea

    elif agente == "agente_humano":
        await set_estado(contact_id, {"tarea_pendiente": "agente_humano"})

    json_data["_recien_completado"] = recien_completado

    if agente in AGENTES_CONTENIDO:
        await set_agente_activo(contact_id, agente)
        await agregar_etiqueta(contact_id, agente)
        async with httpx.AsyncClient() as client:
            await client.patch(
                f"{SUPABASE_URL}/rest/v1/{TABLA_CONV}",
                headers=_headers({"Content-Type": "application/json"}),
                params={"contact_id": f"eq.{contact_id}"},
                json={"intencion_contacto": agente.upper()}
            )

    return agente, texto, json_data


def _respuesta_unificada(agente, texto, json_data):
    jd = json_data or {}
    recien = jd.get("_recien_completado", False)
    return {
        "respuesta": texto,
        "mensaje": texto,
        "agente": agente,
        "agente_activo": agente,
        "siguiente_agente": jd.get("siguiente_agente", agente),
        "escalar": (agente == "agente_humano" and bool(jd.get("escalar", False))),
        # experto
        "dolor_identificado": jd.get("dolor_identificado", ""),
        "solucion_mencionada": jd.get("solucion_mencionada", ""),
        "interes_confirmado": jd.get("interes_confirmado", False),
        # leads
        "recoleccion_completa_leads": recien if agente == "leads" else False,
        "nombre_prospecto": jd.get("nombre_prospecto", ""),
        "empresa_prospecto": jd.get("empresa_prospecto", ""),
        "mail_prospecto": jd.get("mail_prospecto", ""),
        "link_enviado": jd.get("link_enviado", False),
        # colaboracion
        "recoleccion_completa_colaboracion": recien if agente == "colaboracion" else False,
        "tipo_sinergia": jd.get("tipo_sinergia", ""),
        "nombre_partner": jd.get("nombre_partner", ""),
        "empresa_partner": jd.get("empresa_partner", ""),
        "mail_partner": jd.get("mail_partner", ""),
        "telefono_partner": jd.get("telefono_partner", ""),
        "red_social_partner": jd.get("red_social_partner", ""),
    }


async def _procesar_endpoint(request: Request):
    body = await request.json()
    contact_id = str(body.get("contact_id", ""))
    mensaje = body.get("mensaje_usuario", "")
    if not contact_id or not mensaje:
        return JSONResponse(_respuesta_unificada("charla", "No pude procesar tu mensaje. Intentá de nuevo.", {}))
    agente, texto, json_data = await manejar_turno(contact_id, mensaje)
    if texto is None:
        return JSONResponse(_respuesta_unificada("charla", "Tardé más de lo esperado. ¿Podés repetir tu mensaje?", {}))
    return JSONResponse(_respuesta_unificada(agente, texto, json_data))


# ─────────────────────────────────────────────
# ENDPOINTS
# ─────────────────────────────────────────────

@app.get("/")
async def health():
    return {"status": "Nico activo — Nexent Agent 2.0 (router centralizado)"}


@app.post("/orquestador")
async def orquestador(request: Request):
    return await _procesar_endpoint(request)


@app.post("/experto")
async def experto(request: Request):
    return await _procesar_endpoint(request)


@app.post("/leads")
async def leads(request: Request):
    return await _procesar_endpoint(request)


@app.post("/colaboracion")
async def colaboracion(request: Request):
    return await _procesar_endpoint(request)


@app.post("/agente_humano")
async def agente_humano(request: Request):
    return await _procesar_endpoint(request)
