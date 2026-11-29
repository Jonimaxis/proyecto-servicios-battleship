# Hundir la flota por voz con un robot ABB

Proyecto 2 de **Robótica de Servicios**. El jugador dice en voz alta una casilla
(«ce tres»), el programa comprueba si es agua, tocado o hundido, lo anuncia por
los altavoces y un **robot ABB** lo marca en un tablero de papel: un punto para
el agua, una cruz para el tocado y una línea sobre el barco cuando se hunde.

Todo funciona **sin internet**: el reconocimiento de voz usa [Vosk](https://alphacephei.com/vosk/)
y la voz que habla usa [Piper](https://github.com/OHF-Voice/piper1-gpl).

## Cómo funciona

Cada turno sigue estos pasos:

1. **Oír** (`voice_recognition.py`): Vosk escucha el micrófono hasta 10 s y
   convierte «ce tres» en `C3`. También se puede escribir la casilla o hacer
   clic en el tablero.
2. **Calcular** (`main.py`): el tablero es una matriz en la que cada barco
   tiene su número. Con ella se decide si el disparo es agua, tocado o hundido.
3. **Mostrar** (`interfaz.py`): animación del disparo (chapoteo o explosión),
   registro de la partida y estado del robot y del micrófono.
4. **Hablar** (`hablar.py`): se oye «Agua», «Tocado» o «Hundido».
5. **Dibujar** (programa RAPID del robot): Python le manda la orden por un
   socket TCP (por ejemplo `C3,X`). El robot la dibuja y responde `OK`.
6. Cuando llega el `OK`, se vuelve a escuchar la siguiente casilla.

Si el robot no está conectado, el programa funciona en **modo simulación**: se
juega igual y las órdenes solo se muestran en pantalla.

## Archivos

| Archivo | Qué hace |
|---|---|
| `main.py` | Programa principal: tablero, reglas, conexión con el robot y control de la partida. **Es el que se ejecuta.** |
| `interfaz.py` | Ventana (tkinter): colocar barcos, disparar, animaciones y panel de estado del sistema. |
| `voice_recognition.py` | Reconocimiento de voz con Vosk (casillas de la A1 a la J10). |
| `hablar.py` | Síntesis de voz con Piper. |
| `descargar_modelos.py` | Descarga los modelos de voz, que no van en el repositorio por su tamaño. |
| `requirements.txt` | Dependencias de Python. |

El programa RAPID del robot no está en este repositorio. Lo que tiene que
hacer se explica en [Comunicación con el robot](#comunicación-con-el-robot-rapid).

## Requisitos

- **Python 3.10 o superior**. Funciona en **Linux** (probado en Ubuntu con
  Python 3.13) y en **Windows**.
- **FFmpeg**: `hablar.py` usa `ffplay` para reproducir la voz.
  - **Linux** (Ubuntu/Debian):
    ```bash
    sudo apt install ffmpeg libportaudio2 python3-tk
    ```
    `libportaudio2` la necesita `sounddevice` para el micrófono, y `python3-tk`
    es para la ventana (con conda ya viene incluida).
  - **Windows**:
    ```powershell
    winget install Gyan.FFmpeg
    ```
    Después, abrid una terminal nueva y comprobad que `ffplay -version`
    funciona. En Windows no hace falta nada más: PortAudio viene con
    `sounddevice` y tkinter con el instalador de Python.
- **Micrófono y altavoces.**
- Para jugar con el robot: un controlador ABB con el programa RAPID en marcha y
  conectado a la misma red que el ordenador. En un IRC5 hace falta la opción
  *PC Interface* para poder usar sockets.

## Instalación

```bash
git clone <url-del-repositorio>
cd <carpeta-del-repositorio>

# Entorno (conda o venv, el que prefiráis)
conda create -n servicios python=3.13
conda activate servicios
#   o bien, con venv:
#     python -m venv .venv
#     source .venv/bin/activate      (Linux)
#     .venv\Scripts\activate         (Windows)

python -m pip install -r requirements.txt

# Modelos de voz (~115 MB, solo la primera vez)
python descargar_modelos.py
```

`descargar_modelos.py` deja en la carpeta del proyecto el modelo de Vosk
(`vosk-model-small-es-0.42/`) y la voz de Piper (`es_ES-sharvard-medium.onnx` y su
`.json`). Si ya están descargados, no hace nada.

## Configuración

Todo se ajusta con constantes al principio de cada archivo.

**`main.py`**

| Constante | Para qué |
|---|---|
| `ROBOT_IP`, `ROBOT_PUERTO` | Dirección del controlador. `127.0.0.1` sirve para RobotStudio en el mismo ordenador; para el robot real, poned su IP (en el puerto de servicio de un IRC5 es `192.168.125.1`). |
| `ESPERAR_OK_ROBOT` | Esperar el `OK` del robot después de cada orden. |
| `MAX_FILAS_ROBOT`, `MAX_COLUMNAS_ROBOT` | Hasta dónde sabe dibujar el RAPID (`Parse_Cell`): filas A–H y columnas 1–11. No se deja configurar un tablero más grande. |
| `ESCUCHA_AUTOMATICA` | Volver a escuchar sola después de cada turno. |
| `FILAS`, `COLUMNAS`, `FLOTA` | Partida por defecto. También se cambia desde la ventana, con «Configurar partida». |

**`voice_recognition.py`**

| Constante | Para qué |
|---|---|
| `DISPOSITIVO_ID` | Número del micrófono. `None` usa el predeterminado. Para ver la lista: `python -m sounddevice`. El número cambia de un ordenador a otro. |
| `TIEMPO_MAX_ESCUCHA` | Segundos que se escucha antes de rendirse (10 por defecto). |
| `CONFIANZA_MINIMA` | Confianza mínima de Vosk para aceptar una casilla (0.80 por defecto). |

**`interfaz.py`**: `EMPEZAR_EN_PANTALLA_COMPLETA = True` abre la ventana
directamente en pantalla completa.

## Ejecución

Desde la carpeta del proyecto (los modelos se buscan ahí):

```bash
python main.py
```

Para jugar con el robot, arrancad **primero el programa RAPID** (PP a main →
Play) y después `python main.py`. Si Python ya estaba abierto, pulsad
**«Reconectar robot»**.

Otras pruebas, sin el juego completo:

```bash
python interfaz.py            # solo la ventana: robot y voz simulados
python voice_recognition.py   # solo el micrófono: imprime lo que entiende
```

## Cómo se juega

1. **Colocación.** Haz clic en el tablero para colocar cada barco (clic derecho
   para girarlo) o pulsa «Aleatorio». Con «Configurar partida» se eligen el
   tamaño del tablero (de 5×5 a 10×10) y los barcos.

2. **Partida.** Pulsa «Empezar partida» y di una casilla: «a uno», «ce
   tres», «jota diez»... También puedes escribirla (`C3`) o hacer clic.
3. **Panel de estado** (columna derecha):
   - Luces de **Robot**, **Micrófono** y **Voz**: verde si funciona, rojo si
     no, con el motivo al lado.
   - Qué está haciendo el robot y el último mensaje enviado a RAPID.
   - Lo que ha entendido Vosk («Has dicho: ce tres → C3»), la barra de volumen
     y la cuenta atrás de la escucha.
4. **PARAR PARTIDA (STOP)**: envía `STOP` al robot, deja de escuchar y detiene
   la partida. El programa RAPID sale de su bucle, así que para volver a usar el
   robot hay que reiniciarlo y pulsar «Reconectar robot».
5. **Pantalla completa**: **F11** o el botón del panel. **Esc** para salir. El
   tablero se agranda para ocupar la pantalla.

## Comunicación con el robot (RAPID)

Python se conecta como **cliente TCP** a `ROBOT_IP:ROBOT_PUERTO`. El programa
RAPID hace de servidor (`SocketCreate`, `SocketBind`, `SocketListen`,
`SocketAccept`) en `127.0.0.1:5500` (ver `Module1.mod`). Cada mensaje es
texto ASCII **sin** `;` al final, que es lo que entiende `Process_Command`:

| Mensaje | Significado | Respuesta |
|---|---|---|
| `C4,O` | Círculo en C4 (agua) | `DIBUJANDO:O` y luego `OK` |
| `C4,X` | Cruz en C4 (tocado) | `DIBUJANDO:X` y luego `OK` |
| `C3,-,C2,C5` | Cruz en C3 (el disparo que hunde) y línea de C2 a C5 (de punta a punta del barco) | `DIBUJANDO:-` y luego `OK` |
| `STOP` | El RAPID sale del bucle y cierra el socket | `STOPING` |

Si el RAPID no entiende un mensaje responde `COMANDO INVALIDO`; Python lo
muestra como error en lugar de quedarse esperando el `OK`.

Las filas son letras (A = primera fila) y las columnas números (1 = primera
columna). Python espera el `OK` antes de mandar la siguiente orden.

## Problemas frecuentes

- **Sale «Modo simulación» con el robot real.** El texto entre paréntesis en la
  terminal indica la causa:
  - `Connection refused`: el programa RAPID no está esperando en
    `SocketAccept`, o su `SocketBind` usa otra IP u otro puerto. En el robot
    real tiene que ser la IP del controlador, no `127.0.0.1`.
  - `timed out` o `No route to host`: problema de red. Comprobad el cable y que
    `ping <IP del robot>` responda.
- **La luz de Micrófono o de Voz está en rojo.** Revisad `DISPOSITIVO_ID` (con
  `python -m sounddevice`) y que exista la carpeta `vosk-model-small-es-0.42/`
  (con `python descargar_modelos.py`). Ejecutad el programa desde la carpeta
  del proyecto.
- **No se oye la voz.** Comprobad que `ffplay` está instalado (`ffplay -version`)
  y que existen los archivos `es_ES-sharvard-medium.onnx` y `.onnx.json`.
