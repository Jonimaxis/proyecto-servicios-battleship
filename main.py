"""
main.py - Cerebro central de "Hundir la flota" con robot ABB
=============================================================

Archivos del proyecto:
    main.py      -> este archivo: tablero (matriz), reglas y control de todo
    interfaz.py  -> ventana para colocar barcos y disparar (avisa al main)
    hablar.py    -> dice en voz alta "Agua", "Tocado", "Hundido"  (talk(texto))
    voice_recognition.py -> escucha la casilla que dice el jugador (Vosk, offline)
    RAPID        -> Module1: el robot dibuja O / X / línea y responde "OK"

El tablero es una MATRIZ:
    matriz[f][c] = 0       -> agua
    matriz[f][c] = 1, 2... -> casilla ocupada por el barco número 1, 2...
Cada barco tiene un número distinto, así se sabe exactamente qué barco se ha
tocado y si ya tiene todas sus casillas atacadas (hundido).

Turno de juego:
    1. Llega la casilla (micrófono, texto escrito o clic en el tablero).
    2. El main calcula AGUA / TOCADO / HUNDIDO con la matriz.
    3. hablar.py lo dice en voz alta.
    4. Se envía la orden a RAPID y se espera el "OK" del robot.
    5. Se escucha la siguiente casilla.

Ejecutar:  python main.py
"""

import random
import socket
import sys
import threading

# ======================================================================
# CONFIGURACIÓN
# ======================================================================
# Tipos de barco y su longitud (de mayor a menor)
TIPOS_BARCO = {
    "Portaaviones": 5,
    "Acorazado": 4,
    "Crucero": 3,
    "Submarino": 3,
    "Destructor": 2,
}

# Partida por defecto (se puede cambiar desde la interfaz)
FILAS = 8
COLUMNAS = 10
FLOTA = {"Crucero": 1, "Destructor": 2}     # tipo -> cuántos barcos

# Límites de la configuración
MIN_LADO, MAX_LADO = 5, 10
MAX_POR_TIPO = 3
MAX_BARCOS = 8
MAX_OCUPACION = 0.4             # fracción máxima del tablero ocupada por barcos

LETRAS = "ABCDEFGHIJ"           # una letra por fila

# Robot: deben coincidir con el SocketBind del RAPID
#   RobotStudio en este ordenador -> "127.0.0.1"
#   Robot real                    -> IP del controlador (p. ej. "192.168.125.1")
ROBOT_IP = "127.0.0.1"
ROBOT_PUERTO = 5500
ESPERAR_OK_ROBOT = True         # esperar "OK" del robot tras cada orden

# Hasta dónde sabe dibujar el RAPID (procedimiento Parse_Cell):
#   filas A..H (8) y columnas 1..11
MAX_FILAS_ROBOT = 8
MAX_COLUMNAS_ROBOT = 11

# Tras el OK del robot, volver a escuchar automáticamente (si hay reconocimiento de voz)
ESCUCHA_AUTOMATICA = True

# Valores de la matriz de disparos
SIN_DISPARAR = 0
DISPARO_AGUA = 1
DISPARO_TOCADO = 2

# Lo que dice hablar.py en cada caso
TEXTO_VOZ = {"agua": "Agua", "tocado": "Tocado", "hundido": "Hundido"}
TEXTO_LOG = {"agua": "Agua", "tocado": "¡Tocado!", "hundido": "¡Tocado y hundido!"}


# ======================================================================
# CASILLAS: "B3" <-> (1, 2)
# ======================================================================
LETRAS_HABLADAS = {
    "A": "A", "BE": "B", "VE": "B", "CE": "C", "DE": "D", "E": "E",
    "EFE": "F", "GE": "G", "HACHE": "H", "I": "I", "JOTA": "J",
}
NUMEROS_HABLADOS = {
    "UNO": "1", "UN": "1", "DOS": "2", "TRES": "3", "CUATRO": "4", "CINCO": "5",
    "SEIS": "6", "SIETE": "7", "OCHO": "8", "NUEVE": "9", "DIEZ": "10",
}


def coord_a_texto(f, c):
    """(1, 2) -> 'B3'"""
    return f"{LETRAS[f]}{c + 1}"


def texto_a_coord(dato, filas=MAX_LADO, columnas=MAX_LADO):
    """
    Convierte lo que llegue (voz, texto escrito...) a (fila, col) desde 0.
    Acepta: "B5", "b 5", "B-5", "ce cuatro", "jota diez", (1, 4)...
    Lanza ValueError si no es una casilla válida del tablero.
    """
    if isinstance(dato, (tuple, list)) and len(dato) == 2:
        f, c = int(dato[0]), int(dato[1])
    else:
        s = str(dato).strip().upper()
        for a, b in zip("ÁÉÍÓÚ", "AEIOU"):
            s = s.replace(a, b)
        for sep in "-,.;:()¿?¡!":
            s = s.replace(sep, " ")
        palabras = s.split()
        if palabras:
            palabras[0] = LETRAS_HABLADAS.get(palabras[0], palabras[0])
        s = "".join(NUMEROS_HABLADOS.get(p, p) for p in palabras)
        if len(s) < 2 or s[0] not in LETRAS or not s[1:].isdigit():
            raise ValueError(f"No entiendo «{dato}». Di, por ejemplo, B3.")
        f, c = LETRAS.index(s[0]), int(s[1:]) - 1
    if not (0 <= f < filas and 0 <= c < columnas):
        raise ValueError(f"«{dato}» está fuera del tablero.")
    return f, c


# Nombres que usa la prueba de interfaz.py (python interfaz.py)
nombre_casilla = coord_a_texto


def casilla_desde_nombre(texto, filas=FILAS, columnas=COLUMNAS):
    try:
        return texto_a_coord(texto, filas, columnas)
    except ValueError:
        return None


# ======================================================================
# TABLERO (con matrices)
# ======================================================================
class Tablero:
    """
    Datos principales:
        matriz[f][c]          0 = agua, N = barco número N
        matriz_disparos[f][c] 0 = sin disparar, 1 = agua, 2 = tocado
        fase                  "colocacion" -> "juego" -> "fin"

    'barcos', 'hundidos' y 'disparos' NO guardan nada: se calculan a partir
    de las matrices en el formato que necesita interfaz.py para dibujar.
    """

    def __init__(self, filas=FILAS, columnas=COLUMNAS, flota=None):
        self.filas = filas
        self.columnas = columnas
        self.flota = dict(FLOTA if flota is None else flota)
        # Barcos a colocar, de mayor a menor: el barco N es lista_barcos[N-1]
        self.lista_barcos = [(tipo, largo) for tipo, largo in TIPOS_BARCO.items()
                             for _ in range(self.flota.get(tipo, 0))]
        self.fase = "colocacion"
        self._vaciar()

    def _vaciar(self):
        self.matriz = [[0] * self.columnas for _ in range(self.filas)]
        self.matriz_disparos = [[SIN_DISPARAR] * self.columnas for _ in range(self.filas)]
        self.num_colocados = 0

    # ---------------- consultas sobre la matriz ----------------
    def casillas_de(self, num_barco):
        """Casillas [(f, c), ...] del barco num_barco, de un extremo al otro."""
        return [(f, c) for f in range(self.filas) for c in range(self.columnas)
                if self.matriz[f][c] == num_barco]

    def esta_hundido(self, num_barco):
        return all(self.matriz_disparos[f][c] == DISPARO_TOCADO
                   for f, c in self.casillas_de(num_barco))

    def terminado(self):
        return self.num_colocados > 0 and all(
            self.esta_hundido(n) for n in range(1, self.num_colocados + 1))

    def num_disparos(self):
        return sum(d != SIN_DISPARAR for fila in self.matriz_disparos for d in fila)

    # ---------------- vistas para interfaz.py ----------------
    @property
    def barcos(self):
        return [self.casillas_de(n) for n in range(1, self.num_colocados + 1)]

    @property
    def hundidos(self):
        return [self.casillas_de(n) for n in range(1, self.num_colocados + 1)
                if self.esta_hundido(n)]

    @property
    def disparos(self):
        return {(f, c): ("agua" if d == DISPARO_AGUA else "tocado")
                for f, fila in enumerate(self.matriz_disparos)
                for c, d in enumerate(fila) if d != SIN_DISPARAR}

    def tipo_de(self, barco):
        """Tipo ("Crucero"...) de un barco, dado por sus casillas."""
        f, c = barco[0]
        return self.lista_barcos[self.matriz[f][c] - 1][0]

    def ocupada(self, f, c):
        return self.matriz[f][c] != 0

    def siguiente_barco(self):
        """Longitud del próximo barco a colocar, o None si ya están todos."""
        n = self.num_colocados
        return self.lista_barcos[n][1] if n < len(self.lista_barcos) else None

    def siguiente_tipo(self):
        n = self.num_colocados
        return self.lista_barcos[n][0] if n < len(self.lista_barcos) else None

    def colocacion_completa(self):
        return self.num_colocados == len(self.lista_barcos)

    # ---------------- fase de colocación ----------------
    def celdas_libres(self, f, c, largo, horizontal):
        """Casillas que ocuparía un barco empezando en (f, c), o None si no cabe."""
        celdas = [(f, c + i) if horizontal else (f + i, c) for i in range(largo)]
        for ff, cc in celdas:
            if not (0 <= ff < self.filas and 0 <= cc < self.columnas) or self.matriz[ff][cc]:
                return None
        return celdas

    def colocar_barco(self, f, c, horizontal):
        """Coloca el siguiente barco empezando en (f, c). Devuelve True si cabe."""
        largo = self.siguiente_barco()
        if self.fase != "colocacion" or largo is None:
            return False
        celdas = self.celdas_libres(f, c, largo, horizontal)
        if celdas is None:
            return False
        self.num_colocados += 1
        for ff, cc in celdas:
            self.matriz[ff][cc] = self.num_colocados     # número del barco
        return True

    def colocar_aleatorio(self, intentos=100):
        """Coloca toda la flota al azar. Devuelve False si no lo consigue."""
        if self.fase != "colocacion":
            return False
        for _ in range(intentos):
            self._vaciar()
            for _, largo in self.lista_barcos:
                opciones = [(f, c, h) for f in range(self.filas) for c in range(self.columnas)
                            for h in (True, False) if self.celdas_libres(f, c, largo, h)]
                if not opciones:
                    break                       # sin hueco: se vuelve a empezar
                self.colocar_barco(*random.choice(opciones))
            else:
                return True
        self._vaciar()
        return False

    def borrar_barcos(self):
        if self.fase == "colocacion":
            self._vaciar()

    def empezar(self):
        if self.fase == "colocacion" and self.colocacion_completa():
            self.fase = "juego"
            return True
        return False

    # ---------------- fase de juego ----------------
    def disparar(self, f, c):
        """
        Devuelve (resultado, barco):
            resultado: "agua" / "tocado" / "hundido" / "repetida" / "invalido"
            barco: casillas del barco tocado (None si es agua)
        """
        if self.fase != "juego" or not (0 <= f < self.filas and 0 <= c < self.columnas):
            return "invalido", None
        if self.matriz_disparos[f][c] != SIN_DISPARAR:
            return "repetida", None

        num_barco = self.matriz[f][c]
        if num_barco == 0:
            self.matriz_disparos[f][c] = DISPARO_AGUA
            return "agua", None

        self.matriz_disparos[f][c] = DISPARO_TOCADO
        barco = self.casillas_de(num_barco)
        if self.esta_hundido(num_barco):
            if self.terminado():
                self.fase = "fin"
            return "hundido", barco
        return "tocado", barco

    # ---------------- depuración ----------------
    def imprimir(self):
        print("     " + " ".join(f"{c + 1:>2}" for c in range(self.columnas)))
        for f in range(self.filas):
            print(f"  {LETRAS[f]}  " + " ".join(f"{v:>2}" for v in self.matriz[f]))
        print()


def validar_config(filas, columnas, flota):
    """Devuelve None si la configuración es válida, o un texto con el problema."""
    if not (MIN_LADO <= filas <= MAX_LADO and MIN_LADO <= columnas <= MAX_LADO):
        return f"El tablero debe medir entre {MIN_LADO} y {MAX_LADO} por lado."
    if filas > MAX_FILAS_ROBOT or columnas > MAX_COLUMNAS_ROBOT:
        return (f"El robot solo puede dibujar hasta {MAX_FILAS_ROBOT} filas "
                f"y {MAX_COLUMNAS_ROBOT} columnas.")
    for tipo, n in flota.items():
        if tipo not in TIPOS_BARCO:
            return f"Tipo de barco desconocido: {tipo}."
        if not 0 <= n <= MAX_POR_TIPO:
            return f"Máximo {MAX_POR_TIPO} barcos de cada tipo."
    total = sum(flota.values())
    if total == 0:
        return "Elige al menos un barco."
    if total > MAX_BARCOS:
        return f"Máximo {MAX_BARCOS} barcos en total."
    casillas = sum(TIPOS_BARCO[t] * n for t, n in flota.items())
    limite = int(MAX_OCUPACION * filas * columnas)
    if casillas > limite:
        return (f"Los barcos ocupan {casillas} casillas y en un tablero de "
                f"{filas}×{columnas} caben como mucho {limite}.")
    if not Tablero(filas, columnas, flota).colocar_aleatorio():
        return "No hay forma de colocar todos esos barcos."
    return None


# ======================================================================
# ROBOT (RAPID en RobotStudio)
# ======================================================================
class Robot:
    """
    Mensajes que entiende el RAPID de Module1 (sin ';' al final):
      "C3,O"       -> círculo en C3 (agua)
      "C3,X"       -> X en C3 (tocado)
      "C1,-,C3"    -> X en C3 y línea de C3 a C1 (hundido)
      "STOP"       -> el programa RAPID sale del bucle y cierra el socket
    El robot responde "DIBUJANDO:<símbolo>" al empezar el movimiento y "OK"
    al terminarlo. Si no entiende el mensaje responde "COMANDO INVALIDO".
    Sin conexión, funciona en modo simulación (solo imprime).

    notificar: si se le asigna una función notificar(evento, dato), se le avisa
    de cada mensaje ("enviando"/"simulado", mensaje), de la respuesta ("ok",
    texto), de los errores ("error", texto) y del STOP ("stop", "STOP").
    Se llama desde el hilo que envía, NO desde el de la ventana.
    """

    def __init__(self, ip=ROBOT_IP, puerto=ROBOT_PUERTO):
        self.ip, self.puerto = ip, puerto
        self.sock = None
        self.detalle = ""           # texto para la luz del robot en la interfaz
        self.notificar = None
        self._parado = False
        self.conectar()

    @property
    def conectado(self):
        return self.sock is not None

    def conectar(self):
        """(Re)intenta conectar con RAPID. Devuelve True si lo consigue."""
        self._cerrar_socket()       # sin STOP: solo se suelta la conexión vieja
        self._parado = False
        try:
            self.sock = socket.create_connection((self.ip, self.puerto), timeout=5)
            self.sock.settimeout(None)
            self.detalle = f"Conectado a {self.ip}:{self.puerto}"
            print(f"[ROBOT] {self.detalle}")
        except OSError as e:
            self.sock = None
            self.detalle = f"Modo simulación: sin conexión con {self.ip}:{self.puerto} ({e})"
            print(f"[ROBOT] Sin conexión ({e}). Modo simulación.")
        return self.conectado

    def _avisar(self, evento, dato=""):
        if self.notificar is not None:
            try:
                self.notificar(evento, dato)
            except Exception as e:
                print(f"[ROBOT] Error al avisar a la interfaz: {e}")

    def enviar(self, mensaje):
        """Envía una orden y espera a que el robot termine de dibujar ("OK")."""
        print(f"[ROBOT] -> {mensaje}")
        sock = self.sock            # copia local: parar() puede poner self.sock a None
        if sock is None:
            self._avisar("simulado", mensaje)
            return
        self._avisar("enviando", mensaje)
        try:
            sock.sendall(mensaje.encode("ascii"))
            recibido = "OK (sin esperar respuesta)"
            if ESPERAR_OK_ROBOT:
                recibido = ""
                while "OK" not in recibido.upper():
                    datos = sock.recv(64)
                    if not datos:
                        raise ConnectionError("El robot ha cerrado la conexión")
                    recibido += datos.decode("ascii", errors="ignore")
                    if "INVALIDO" in recibido.upper():
                        # La conexión sigue bien: el RAPID solo ha rechazado el mensaje
                        self._avisar("error", f"el robot no ha entendido «{mensaje}»")
                        raise RuntimeError(f"El robot no ha entendido «{mensaje}»")
                print(f"[ROBOT] <- {recibido.strip()}")
                recibido = "OK"     # llega junto a "DIBUJANDO:X": se muestra solo el OK
            self._avisar("ok", recibido.strip())
        except OSError as e:        # incluye ConnectionError
            if self._parado:        # la conexión la ha cortado el STOP: no es un fallo
                return
            self._cerrar_socket()   # conexión rota: se pasa a modo simulación
            self.detalle = f"Conexión perdida ({e})"
            self._avisar("error", str(e))
            raise

    def marcar(self, f, c, resultado, barco=None):
        casilla = coord_a_texto(f, c)
        if resultado == "agua":
            self.enviar(f"{casilla},O")
        elif resultado == "tocado":
            self.enviar(f"{casilla},X")
        else:
            # Hundido: "EXTREMO,-,ULTIMO" -> el RAPID pone una X en ULTIMO
            # y traza la línea de ULTIMO a EXTREMO (todo el barco).
            ini, fin = barco[0], barco[-1]
            if (f, c) == fin:
                extremo, ultimo = ini, fin
            elif (f, c) == ini:
                extremo, ultimo = fin, ini
            else:
                # Se ha hundido disparando en medio del barco: primero la X
                # de esa casilla y luego la línea de punta a punta (la X que
                # el RAPID repasa en la punta ya estaba dibujada).
                self.enviar(f"{casilla},X")
                extremo, ultimo = ini, fin
            if self._parado:        # se ha pulsado PARAR entre los dos mensajes
                return
            self.enviar(f"{coord_a_texto(*extremo)},-,{coord_a_texto(*ultimo)}")

    def parar(self):
        """Botón PARAR: envía "STOP" sin esperar respuesta y corta la conexión
        (así se desbloquea cualquier espera de "OK"). El RAPID sale de su bucle,
        así que para volver a usar el robot hay que reiniciar el programa RAPID
        y pulsar «Reconectar robot»."""
        print("[ROBOT] -> STOP")
        self._parado = True
        sock, self.sock = self.sock, None
        if sock is not None:
            try:
                sock.sendall(b"STOP")
            except OSError:
                pass
            try:
                sock.shutdown(socket.SHUT_RDWR)     # despierta al hilo que espera el OK
            except OSError:
                pass
            sock.close()
            self.detalle = "Desconectado tras el STOP"
        self._avisar("stop", "STOP")

    def _cerrar_socket(self):
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
        self.sock = None

    def cerrar(self):
        """Al cerrar la ventana: envía STOP para que el programa RAPID termine."""
        if self.sock is None:
            return
        print("[ROBOT] -> STOP")
        try:
            self.sock.sendall(b"STOP")
            self.sock.settimeout(2)
            print(f"[ROBOT] <- {self.sock.recv(64).decode('ascii', errors='ignore')}")
        except OSError:
            pass
        self._cerrar_socket()


# ======================================================================
# VOZ (hablar.py) Y ESCUCHA (voice_recognition.py)
# ======================================================================
hablar = None
voz = None
ERRORES_MODULOS = {}            # "voz"/"micro" -> por qué no se ha podido cargar


def cargar_modulos():
    """Carga hablar.py y voice_recognition.py; si fallan, el main funciona sin ellos."""
    global hablar, voz
    try:
        import hablar as _hablar
        hablar = _hablar
    except Exception as e:      # falta piper, el modelo .onnx...
        ERRORES_MODULOS["voz"] = f"{type(e).__name__}: {e}"
        print(f"[MAIN] hablar.py no disponible ({e}). La voz solo se imprime.")
    try:
        import voice_recognition as _voz
        _voz.cargar()           # cargar el modelo ahora y no en el primer turno
        voz = _voz
    except Exception as e:      # falta vosk, el modelo, el micrófono...
        ERRORES_MODULOS["micro"] = f"{type(e).__name__}: {e}"
        print(f"[MAIN] Reconocimiento de voz no disponible ({e}). Usa el texto o el clic.")


def decir(texto):
    print(f"[VOZ] {texto}")
    if hablar is not None:
        try:
            hablar.talk(texto)
        except Exception as e:
            print(f"[VOZ] Error al hablar: {e}")


# ======================================================================
# CONTROL DE LA PARTIDA (recibe los avisos de interfaz.py)
# ======================================================================
class Partida:
    def __init__(self, root, robot, modulo_interfaz):
        self.robot = robot
        self.tablero = Tablero()
        self.ocupado = False            # True mientras habla / se mueve el robot / escucha
        self.detenida = False           # True tras pulsar PARAR (STOP)
        self.ui = modulo_interfaz.Interfaz(root, {
            "reconectar": self.reconectar,
            "parar": self.parar,
            "configurar": self.configurar,
            "colocar": self.colocar,
            "aleatorio": self.aleatorio,
            "borrar": self.borrar,
            "empezar": self.empezar,
            "disparar": self.disparar,
            "texto": self.texto,
            "escuchar": self.escuchar,
            "nueva_partida": self.nueva_partida,
        })
        self.ui.actualizar(self.tablero)
        # El robot avisa a la interfaz de cada mensaje (desde su hilo -> en_hilo_interfaz)
        robot.notificar = lambda evento, dato: self.ui.en_hilo_interfaz(
            self.ui.evento_robot, evento, dato)
        self._mostrar_conexiones()
        self.ui.evento_robot("esperando")

    def _mostrar_conexiones(self):
        """Luces de Robot, Micrófono y Voz en la interfaz."""
        self.ui.luz("robot", self.robot.conectado, self.robot.detalle)
        if voz is not None:
            detalle = "Vosk cargado"
            try:
                detalle += f" · {voz.nombre_micro()}"
            except Exception:
                pass
            if hasattr(voz, "CONFIANZA_MINIMA"):
                detalle += f" · confianza mín. {voz.CONFIANZA_MINIMA * 100:.0f} %"
        else:
            detalle = ERRORES_MODULOS.get("micro", "No cargado")
        self.ui.luz("micro", voz is not None, detalle)
        self.ui.luz("voz", hablar is not None,
                    "Piper cargado" if hablar is not None
                    else ERRORES_MODULOS.get("voz", "No cargado"))

    # ---------- trabajo lento (voz, robot, escucha) en otro hilo ----------
    def _en_segundo_plano(self, trabajo, al_terminar=None):
        """Ejecuta trabajo() sin congelar la ventana; luego al_terminar()."""
        self.ocupado = True
        self.ui.bloquear(True)

        def hilo():
            try:
                trabajo()
            except Exception as e:
                print(f"[MAIN] Error: {e}")
                if not self.detenida:   # tras un STOP no se muestra el error
                    self.ui.en_hilo_interfaz(self.ui.mostrar_mensaje, f"Error: {e}")
            finally:
                self.ui.en_hilo_interfaz(self._fin_trabajo, al_terminar)

        threading.Thread(target=hilo, daemon=True).start()

    def _fin_trabajo(self, al_terminar):
        self.ocupado = False
        self.ui.bloquear(False)
        if al_terminar:
            al_terminar()

    def _siguiente_turno(self):
        if self.tablero.fase == "juego" and ESCUCHA_AUTOMATICA and voz is not None:
            self.escuchar()

    # ---------- fase de colocación ----------
    def configurar(self, filas, columnas, flota):
        self.detenida = False
        self.tablero = Tablero(filas, columnas, flota)
        self.ui.limpiar_log()
        self.ui.actualizar(self.tablero)
        self.ui.evento_robot("esperando")

    def colocar(self, f, c, horizontal):
        if self.tablero.colocar_barco(f, c, horizontal):
            self.ui.actualizar(self.tablero)
        else:
            self.ui.mostrar_mensaje("No cabe ahí. Prueba otra casilla u orientación.")

    def aleatorio(self):
        self.tablero.colocar_aleatorio()
        self.ui.actualizar(self.tablero)

    def borrar(self):
        self.tablero.borrar_barcos()
        self.ui.actualizar(self.tablero)

    def empezar(self):
        if not self.tablero.empezar():
            return
        print("[MAIN] Matriz del tablero:")
        self.tablero.imprimir()
        self.ui.escribir_log("=== Empieza la partida ===")
        self.ui.actualizar(self.tablero)
        self.ui.mostrar_mensaje("Pulsa 🎤, escribe una casilla (ej. B3) o haz clic.")
        self._siguiente_turno()

    def nueva_partida(self):
        if self.ocupado:
            return
        t = self.tablero
        self.configurar(t.filas, t.columnas, t.flota)

    # ---------- fase de juego ----------
    def escuchar(self):
        if self.ocupado or self.tablero.fase != "juego":
            return
        if voz is None:
            self.ui.aviso("Voz", "El reconocimiento de voz no está disponible.\n"
                                 "Escribe la casilla o haz clic en el tablero.")
            return
        self.ui.mostrar_mensaje("🎤 Escuchando...")
        self.ui.empezar_escucha(getattr(voz, "TIEMPO_MAX_ESCUCHA", 10),
                                lambda: getattr(voz, "nivel", 0.0))
        oido = {}

        def trabajo():
            oido["texto"] = voz.obtener_disparo()

        self._en_segundo_plano(trabajo, lambda: self._oido(oido.get("texto")))

    def _oido(self, texto):
        """Al acabar de escuchar: muestra lo que ha entendido Vosk y dispara."""
        self.ui.terminar_escucha()
        if self.detenida or self.tablero.fase != "juego":
            return
        casilla = None
        if texto:
            try:
                casilla = coord_a_texto(*texto_a_coord(texto, self.tablero.filas,
                                                       self.tablero.columnas))
            except ValueError:
                pass
        # Lo que ha entendido Vosk ("ce tres"); "ultimo_texto" era el nombre antiguo
        dicho = (getattr(voz, "ultimo_oido", "") or getattr(voz, "ultimo_texto", "")
                 or texto or "")
        motivo = None
        if not texto and dicho in getattr(voz, "coordenadas", {}):
            # Ha oído una casilla pero no la ha devuelto: no superó CONFIANZA_MINIMA
            motivo = "confianza insuficiente, repite la casilla"
        self.ui.mostrar_oido(dicho, casilla, motivo)
        self.texto(texto)

    # ---------- sistema: reconectar y parada ----------
    def reconectar(self):
        if self.ocupado:
            return
        self.ui.mostrar_mensaje("Conectando con el robot…")
        self.ui.luz("robot", None, f"Conectando con {self.robot.ip}:{self.robot.puerto}…")

        def al_terminar():
            self._mostrar_conexiones()
            self.ui.evento_robot("esperando")
            self.ui.mostrar_mensaje("Robot conectado." if self.robot.conectado
                                    else "No se ha podido conectar. Sigue en modo simulación.")

        self._en_segundo_plano(self.robot.conectar, al_terminar)

    def parar(self):
        """Botón PARAR: STOP al robot, deja de escuchar y detiene la partida."""
        self.detenida = True
        if voz is not None and hasattr(voz, "cancelar"):
            voz.cancelar()
        self.robot.parar()
        if self.tablero.fase == "juego":
            self.tablero.fase = "fin"
        self.ui.terminar_escucha()
        self.ui.escribir_log("=== Partida detenida (STOP) ===")
        self.ui.actualizar(self.tablero)
        self.ui.mostrar_mensaje("Partida detenida. Reinicia el programa RAPID, pulsa "
                                "«Reconectar robot» y luego «Nueva partida».")
        self._mostrar_conexiones()

    def texto(self, texto):
        """Casilla escrita o escuchada: la convierte y dispara."""
        if not texto:
            # No se ha oído nada a tiempo: no se vuelve a escuchar solo,
            # para no repetir el aviso en bucle si nadie habla.
            self.ui.mostrar_mensaje("No he oído ninguna casilla. Pulsa 🎤 para volver a intentarlo.")
            return
        try:
            f, c = texto_a_coord(texto, self.tablero.filas, self.tablero.columnas)
        except ValueError as e:
            self.ui.mostrar_mensaje(str(e))
            self._en_segundo_plano(lambda: decir("Coordenada no válida"),
                                   self._siguiente_turno)
            return
        self.disparar(f, c)

    def disparar(self, f, c):
        if self.ocupado:
            return
        t = self.tablero
        resultado, barco = t.disparar(f, c)
        nombre = coord_a_texto(f, c)
        print(f"[MAIN] Disparo en {nombre}: {resultado}")

        if resultado == "invalido":
            return
        if resultado == "repetida":
            self.ui.mostrar_mensaje(f"{nombre} ya se había atacado.")
            self._en_segundo_plano(lambda: decir("Casilla ya atacada"),
                                   self._siguiente_turno)
            return

        # Mostrar en la ventana (la animación empieza ya)
        self.ui.escribir_log(f"{nombre}: {TEXTO_LOG[resultado]}")
        self.ui.mostrar_mensaje(f"{nombre}: {TEXTO_LOG[resultado]}")
        self.ui.actualizar(t)

        fin = t.fase == "fin"
        n = t.num_disparos()

        def trabajo():
            decir(TEXTO_VOZ[resultado])               # 1) habla
            self.robot.marcar(f, c, resultado, barco)  # 2) robot marca y espera OK
            if fin and not self.detenida:
                decir(f"Has hundido toda la flota en {n} disparos")

        self._en_segundo_plano(trabajo, self._terminar if fin else self._siguiente_turno)

    def _terminar(self):
        if self.detenida:
            return
        n = self.tablero.num_disparos()
        self.ui.escribir_log(f"=== Fin: {n} disparos ===")
        self.ui.mostrar_mensaje(f"¡Flota hundida en {n} disparos!")
        self.ui.cuando_acabe_animacion(
            lambda: self.ui.aviso("Fin", f"¡Has hundido toda la flota en {n} disparos!"))


# ======================================================================
# ARRANQUE
# ======================================================================
def arrancar():
    # interfaz.py hace "from main import ...": así reutiliza este mismo archivo
    # en lugar de cargarlo por segunda vez.
    sys.modules.setdefault("main", sys.modules[__name__])
    import tkinter as tk
    import interfaz

    cargar_modulos()
    robot = Robot()
    root = tk.Tk()
    Partida(root, robot, interfaz)

    def cerrar():
        robot.cerrar()          # envía "STOP" para que el programa RAPID termine
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", cerrar)
    root.mainloop()


if __name__ == "__main__":
    arrancar()
