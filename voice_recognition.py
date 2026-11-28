"""
voice_recognition.py - Reconocimiento de voz offline (Vosk) para el Battleship

El main lo usa así:
    import voice_recognition
    voice_recognition.cargar()
    casilla = voice_recognition.obtener_disparo()
        # -> "C3" si ha entendido una casilla
        # -> "hola" si ha oído algo que no es una casilla
        # -> None si no ha oído nada, la confianza es insuficiente
        #         o se ha llamado a cancelar()

    Para la interfaz:
    voice_recognition.nivel
    voice_recognition.ultimo_oido
    voice_recognition.cancelar()
    voice_recognition.nombre_micro()

Prueba sola (escucha sin parar e imprime lo que entiende):
    python voice_recognition.py

Instalación:
    python -m pip install vosk sounddevice
    (y la carpeta del modelo vosk-model-small-es-0.42 junto a este archivo)
"""

import array
import json
import math
import queue
import threading
import time
from pathlib import Path

# --------------------------------------------------
# CONFIGURACIÓN
# --------------------------------------------------

# Carpeta del modelo, junto a este archivo (funciona desde cualquier carpeta)
MODELO = Path(__file__).resolve().parent / "vosk-model-small-es-0.42"

# Micrófono: None = el predeterminado del sistema.
# Para ver la lista y su número: python -m sounddevice
DISPOSITIVO_ID = None

# Segundos que se escucha como máximo antes de rendirse
TIEMPO_MAX_ESCUCHA = 10

# Confianza mínima necesaria para aceptar un comando (0.0 - 1.0)
CONFIANZA_MINIMA = 0.80

# Órdenes generales del juego (de momento solo se muestran por pantalla)
ordenes = [
    "vamos a jugar",
    "dibuja tablero",
    "posiciona barcos",
    "empezamos",
    "salir juego"
]

# Letras pronunciadas en español (A..J: tablero de hasta 10x10)
letras = {
    "a": "a",
    "ve": "b",
    "ce": "c",
    "de": "d",
    "e": "e",
    "efe": "f",
    "ge": "g",
    "hache": "h",
    "y": "i",
    "jota": "j"
}

numeros = {
    "uno": 1,
    "dos": 2,
    "tres": 3,
    "cuatro": 4,
    "cinco": 5,
    "seis": 6,
    "siete": 7,
    "ocho": 8,
    "nueve": 9,
    "diez": 10
}

# Crear todas las coordenadas permitidas: "ce tres" -> "C3"
coordenadas = {}

for letra_voz, letra_tablero in letras.items():
    for numero_voz, numero in numeros.items():

        frase = f"{letra_voz} {numero_voz}"
        coordenada = f"{letra_tablero.upper()}{numero}"

        coordenadas[frase] = coordenada

# Gramática completa: Vosk solo intentará reconocer estas frases
comandos = ordenes + list(coordenadas.keys()) + ["[unk]"]

# Se rellenan en cargar()
_recognizer = None
_frecuencia = None

# Estado de la escucha (lo lee la interfaz)
nivel = 0.0                     # volumen del micro, de 0 a 1
ultimo_oido = ""                # último texto entendido por Vosk
_cancelar = threading.Event()


# --------------------------------------------------
# INICIALIZACIÓN
# --------------------------------------------------

def cargar():
    """Carga el modelo de Vosk y prepara el micrófono (solo la primera vez)."""
    global _recognizer, _frecuencia

    if _recognizer is not None:
        return

    import sounddevice as sd
    from vosk import Model, KaldiRecognizer, SetLogLevel

    SetLogLevel(-1)
    print("Cargando Vosk...", flush=True)

    if not MODELO.is_dir():
        raise FileNotFoundError(f"No encuentro la carpeta del modelo: {MODELO}")

    model = Model(str(MODELO))

    dispositivo = sd.query_devices(DISPOSITIVO_ID, "input")
    _frecuencia = int(dispositivo["default_samplerate"])

    _recognizer = KaldiRecognizer(
        model,
        _frecuencia,
        json.dumps(comandos, ensure_ascii=False)
    )

    # Activar la información de confianza de cada palabra
    _recognizer.SetWords(True)

    print("Modelo cargado correctamente.")
    print("Micrófono:", dispositivo["name"])
    print("Frecuencia:", _frecuencia)
    print(f"Confianza mínima: {CONFIANZA_MINIMA * 100:.0f}%")


def nombre_micro():
    """Nombre del micrófono (lanza una excepción si no hay ninguno)."""
    import sounddevice as sd
    return sd.query_devices(DISPOSITIVO_ID, "input")["name"]


def cancelar():
    """Corta la escucha en curso: obtener_disparo() devuelve None enseguida."""
    _cancelar.set()


# --------------------------------------------------
# COMPROBACIÓN DE CONFIANZA
# --------------------------------------------------

def comprobar_confianza(resultado):
    """Comprueba que todas las palabras superan la confianza mínima."""

    palabras = resultado.get("result", [])

    if not palabras:
        return False

    # Mostrar la confianza individual de cada palabra
    for palabra in palabras:
        confianza = palabra.get("conf", 0.0)

        print(
            f"Palabra: {palabra['word']} | "
            f"Confianza: {confianza * 100:.2f}%"
        )

    # Obtener la confianza de la palabra menos fiable
    confianza_minima = min(
        palabra.get("conf", 0.0) for palabra in palabras
    )

    # Calcular también la confianza media para mostrarla por pantalla
    confianza_media = sum(
        palabra.get("conf", 0.0) for palabra in palabras
    ) / len(palabras)

    print(f"Confianza media: {confianza_media * 100:.2f}%")
    print(f"Confianza mínima: {confianza_minima * 100:.2f}%")

    # Rechazar el comando si alguna palabra no supera el umbral
    if confianza_minima < CONFIANZA_MINIMA:
        print("Comando rechazado: confianza insuficiente.\n")
        return False

    print("Confianza aceptada.")
    return True


# --------------------------------------------------
# INTERPRETACIÓN DE COMANDOS
# --------------------------------------------------

def procesar_comando(texto):
    """Devuelve ("disparo", "C3"), ("orden", texto) o (None, texto)."""

    texto = texto.lower().strip()

    if texto in ordenes:
        print(f"ORDEN DETECTADA: {texto}")
        return "orden", texto

    if texto in coordenadas:
        print(f"DISPARO EN: {coordenadas[texto]}")
        return "disparo", coordenadas[texto]

    print(f"Comando no reconocido: {texto}")
    return None, texto


# --------------------------------------------------
# ESCUCHAR UNA CASILLA (lo que usa el main)
# --------------------------------------------------

def _calcular_nivel(datos):
    """Volumen de un trozo de audio int16, de 0 (silencio) a 1 (grito)."""

    muestras = array.array("h", datos)

    if not muestras:
        return 0.0

    rms = math.sqrt(sum(m * m for m in muestras) / len(muestras))
    decibelios = 20 * math.log10(rms + 1)

    return max(0.0, min(1.0, (decibelios - 30) / 50))


def _abrir_micro(cola):
    import sounddevice as sd

    def callback(indata, frames, time_info, status):
        global nivel

        if status:
            print("Aviso:", status, flush=True)

        datos = bytes(indata)
        nivel = _calcular_nivel(datos)
        cola.put(datos)

    return sd.RawInputStream(
        device=DISPOSITIVO_ID,
        samplerate=_frecuencia,
        blocksize=_frecuencia // 20,    # trozos de 50 ms
        dtype="int16",
        channels=1,
        callback=callback
    )


def obtener_disparo(tiempo_max=None):
    """Escucha hasta oír una casilla. Ver la explicación al principio del archivo."""

    global nivel, ultimo_oido

    if tiempo_max is None:
        tiempo_max = TIEMPO_MAX_ESCUCHA

    cargar()

    cola_audio = queue.Queue()
    _recognizer.Reset()          # olvidar lo oído en el turno anterior
    _cancelar.clear()
    ultimo_oido = ""
    limite = time.time() + tiempo_max

    print("Escuchando... di una casilla, por ejemplo 'ce tres'.", flush=True)

    try:
        with _abrir_micro(cola_audio):
            while time.time() < limite:

                if _cancelar.is_set():
                    print("Escucha cancelada.", flush=True)
                    return None

                try:
                    datos = cola_audio.get(timeout=0.5)

                except queue.Empty:
                    continue

                if _recognizer.AcceptWaveform(datos):

                    # Obtener tanto el texto como su confianza
                    resultado = json.loads(_recognizer.Result())
                    texto = resultado.get("text", "").strip()

                    if not texto:
                        continue

                    print("Vosk:", texto, flush=True)
                    ultimo_oido = texto

                    # Si la confianza es insuficiente, seguir escuchando
                    if not comprobar_confianza(resultado):
                        continue

                    tipo, valor = procesar_comando(texto)

                    if tipo == "disparo":
                        return valor

                    if tipo is None:
                        return valor

                    # Una orden durante la partida: se ignora
                    # y se sigue escuchando

    finally:
        nivel = 0.0

    # Se acabó el tiempo: mirar si quedaba algo a medio reconocer
    resultado = json.loads(_recognizer.FinalResult())
    texto = resultado.get("text", "").strip()

    if texto:
        ultimo_oido = texto

        # Comprobar también la confianza del resultado final
        if comprobar_confianza(resultado):

            tipo, valor = procesar_comando(texto)

            if tipo == "disparo":
                return valor

    return None


# --------------------------------------------------
# PRUEBA: RECONOCIMIENTO EN TIEMPO REAL
# --------------------------------------------------

if __name__ == "__main__":

    cargar()

    print("Di comandos como 'ce tres'.")
    print("Pulsa Ctrl+C para salir.\n")

    cola_audio = queue.Queue()

    try:
        with _abrir_micro(cola_audio):

            while True:

                datos = cola_audio.get()

                if _recognizer.AcceptWaveform(datos):

                    resultado = json.loads(_recognizer.Result())
                    texto = resultado.get("text", "").strip()

                    if texto:

                        print("Vosk:", texto, flush=True)

                        # Procesar únicamente comandos con suficiente confianza
                        if comprobar_confianza(resultado):
                            procesar_comando(texto)

    except KeyboardInterrupt:

        resultado = json.loads(_recognizer.FinalResult())
        texto = resultado.get("text", "").strip()

        if texto:
            if comprobar_confianza(resultado):
                procesar_comando(texto)

        print("\nReconocimiento detenido.")
