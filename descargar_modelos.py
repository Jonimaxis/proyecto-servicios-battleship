"""
descargar_modelos.py - Descarga los modelos de voz que no van en el repositorio

    python descargar_modelos.py

Deja junto a este archivo:
    vosk-model-small-es-0.42/        reconocimiento de voz (Vosk, ~40 MB)
    es_ES-sharvard-medium.onnx       voz para hablar (Piper, ~75 MB)
    es_ES-sharvard-medium.onnx.json

Si ya están descargados, no hace nada.
"""

import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

CARPETA = Path(__file__).resolve().parent

MODELO_VOSK = "vosk-model-small-es-0.42"
URL_VOSK = f"https://alphacephei.com/vosk/models/{MODELO_VOSK}.zip"
VOZ_PIPER = "es_ES-sharvard-medium"


def progreso(bloques, tam_bloque, total):
    if total > 0:
        hecho = min(100, bloques * tam_bloque * 100 // total)
        print(f"\r  {hecho:3d} %", end="", flush=True)


def descargar_vosk():
    if (CARPETA / MODELO_VOSK).is_dir():
        print(f"[Vosk]  {MODELO_VOSK} ya está descargado.")
        return
    zip_destino = CARPETA / f"{MODELO_VOSK}.zip"
    print(f"[Vosk]  Descargando {URL_VOSK}")
    urllib.request.urlretrieve(URL_VOSK, zip_destino, progreso)
    print("\n[Vosk]  Descomprimiendo...")
    with zipfile.ZipFile(zip_destino) as z:
        z.extractall(CARPETA)
    zip_destino.unlink()
    print(f"[Vosk]  Listo: {CARPETA / MODELO_VOSK}")


def descargar_piper():
    if (CARPETA / f"{VOZ_PIPER}.onnx").is_file() and \
            (CARPETA / f"{VOZ_PIPER}.onnx.json").is_file():
        print(f"[Piper] {VOZ_PIPER} ya está descargada.")
        return
    print(f"[Piper] Descargando la voz {VOZ_PIPER}...")
    subprocess.run([sys.executable, "-m", "piper.download_voices",
                    "--download-dir", str(CARPETA), VOZ_PIPER], check=True)
    print(f"[Piper] Listo: {CARPETA / (VOZ_PIPER + '.onnx')}")


if __name__ == "__main__":
    descargar_vosk()
    try:
        descargar_piper()
    except (subprocess.CalledProcessError, FileNotFoundError):
        print("[Piper] No se pudo descargar la voz. ¿Está instalado piper-tts?\n"
              "        python -m pip install -r requirements.txt")
        sys.exit(1)
