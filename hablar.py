#Este código simplemente recibe el string desde el main. 
#El archivo lo procesará y dirá en voz alta (con el altavoz), la palabra.

#Funciona sin internet
#Hay que instalarse la libreria siguiente
'''
python -m pip install piper-tts
sudo apt install ffmpeg
python -m piper.download_voices es_ES-sharvard-medium
'''

from piper import PiperVoice, SynthesisConfig # Convierte texto a voz mediante IA, Velocidad del audio
from pathlib import Path
import subprocess
import tempfile
import wave

# Cargar la voz una sola vez
modelo = Path(__file__).resolve().parent / "es_ES-sharvard-medium.onnx" # Obtiene la ruta del modelo de voz
voz = PiperVoice.load(str(modelo)) # Carga el modelo de la voz
config = SynthesisConfig(length_scale=1.0) # Configurar velocidad de la voz

def talk(texto: str):
    with tempfile.TemporaryDirectory() as carpeta: # Carpeta temporal
        archivo = Path(carpeta) / "voz.wav" # Ruta del archivo

        with wave.open(str(archivo), "wb") as wav: # Se abre el archivo .vaw
            voz.synthesize_wav(texto, wav, syn_config=SynthesisConfig(speaker_id=1)) # Convierte de texto a audio

        # Reproducir por los altavoces
        subprocess.run(
            ["ffplay", "-nodisp", "-autoexit",
             "-loglevel", "error", str(archivo)],
            check=True
        )


#Para probar el código
'''
def main(): 
    mensaje1 = " Hundido."
    talk(mensaje1)
    mensaje2 = " Agua."
    talk(mensaje2)
    mensaje3 = " Tocado."
    talk(mensaje3)

if __name__ == "__main__":
    main()

'''