"""
interfaz.py - Ventana de "Hundir la flota" (Voice Battleship con robot ABB)
Robótica de Servicios - Proyecto 2

La interfaz NO decide nada: lee el Tablero (main.py) para dibujarlo y,
cuando el usuario hace algo, avisa al main con un callback.

Uso desde main.py:
    ui = Interfaz(root, {
        "configurar":    funcion(filas, columnas, flota),  # flota = {"Crucero": 1, ...}
        "colocar":       funcion(f, c, horizontal),  # clic en fase de colocación
        "aleatorio":     funcion(),
        "borrar":        funcion(),
        "empezar":       funcion(),
        "disparar":      funcion(f, c),              # clic en fase de juego
        "texto":         funcion(texto),             # casilla escrita a mano
        "escuchar":      funcion(),                  # botón del micrófono
        "nueva_partida": funcion(),
    })
    ui.actualizar(tablero)      # redibuja (llamar tras cada cambio del tablero);
                                # si hay disparos nuevos, los anima
    ui.mostrar_mensaje(texto)   # línea de estado
    ui.escribir_log(texto)      # registro de la partida
    ui.bloquear(True / False)   # mientras el robot dibuja o se está escuchando
    ui.aviso(titulo, texto)     # ventana emergente
    ui.cuando_acabe_animacion(funcion)
        # Ejecuta funcion cuando terminen las animaciones de disparo
        # (p. ej. el aviso de fin de partida, para no tapar la explosión).
    ui.en_hilo_interfaz(funcion, *args)
        # Para llamar a la interfaz desde OTRO hilo (voz, robot): tkinter
        # solo se puede tocar desde el hilo principal.
    ui.pantalla_completa(True / False / None)
        # Pantalla completa (None = alternar). También con F11, y Esc para salir.
        # El tablero se agranda solo para ocupar el espacio disponible.

  Panel "Sistema" (columna derecha):
    ui.luz(nombre, ok, detalle)     # nombre: "robot" / "micro" / "voz"
                                    # ok: True (verde) / False (rojo) / None (gris)
    ui.evento_robot(evento, dato)   # estado del robot en tiempo real:
        # "enviando", "C3,TOCADO;"  -> «Dibujando cruz en C3…» + último mensaje
        # "simulado", "C3,TOCADO;"  -> igual, pero en modo simulación
        # "ok",       "OK"          -> «OK recibido» y luego «Esperando orden»
        # "error",    texto         -> error en rojo (y luz del robot en rojo)
        # "stop",     "STOP"       -> partida detenida
        # "esperando"               -> «Esperando orden»
    ui.empezar_escucha(segundos, nivel)
        # Cuenta atrás y barra de volumen. nivel = función sin argumentos que
        # devuelve el volumen actual del micro entre 0 y 1 (o None).
    ui.terminar_escucha()
    ui.mostrar_oido(dicho, casilla, motivo=None)
        # «Has dicho: ce tres → C3» (casilla None = no válida;
        #  motivo = por qué no se acepta, p. ej. "confianza insuficiente")

  Callbacks nuevos (opcionales):
        "reconectar":    funcion(),   # botón «Reconectar robot»
        "parar":         funcion(),   # botón «PARAR (STOP)»

Prueba de la interfaz sola (sin main, voz ni robot):
    python interfaz.py
"""

import math
import queue
import random
import time
import tkinter as tk
from tkinter import messagebox

from main import (LETRAS, TIPOS_BARCO, MIN_LADO, MAX_LADO, MAX_POR_TIPO,
                   MAX_BARCOS, MAX_OCUPACION, validar_config)

TAM_TABLERO = 480       # píxeles que ocupa la rejilla al abrir la ventana
MAX_CELDA = 70          # tamaño máximo de celda al abrir la ventana
MAX_CELDA_AMPLIADA = 140  # tamaño máximo de celda al agrandar / pantalla completa
MIN_CELDA = 24          # tamaño mínimo de celda al encoger la ventana
MARGEN = 30             # espacio para las etiquetas A, B... / 1, 2...
EMPEZAR_EN_PANTALLA_COMPLETA = False    # F11 la activa/desactiva, Esc la quita
MS_FOTOGRAMA = 30       # milisegundos entre fotogramas de las animaciones

COLOR_MAR = "#d6ecfa"
COLOR_REJILLA = "#90caf9"
COLOR_OLA = "#a9cfee"
COLOR_AGUA = "#1e88e5"
COLORES_LLAMA = ("#e53935", "#f4511e", "#d32f2f")
COLORES_LLAMA_MEDIA = ("#fb8c00", "#ffa726", "#ff9800")

# Panel de sistema
COLOR_LUZ = {True: "#43a047", False: "#e53935", None: "#9e9e9e"}
COLOR_ESTADO_ROBOT = {
    "esperando": "#2e7d32", "enviando": "#ef6c00", "simulado": "#5c6bc0",
    "ok": "#2e7d32", "error": "#c62828", "stop": "#c62828",
}
MS_VOLVER_A_ESPERA = 1500   # tras el OK, cuánto se muestra antes de «Esperando orden»
MS_ESCUCHA = 50             # refresco de la barra de volumen y la cuenta atrás
MS_COLA_HILOS = 30          # cada cuánto se atienden los avisos de otros hilos


def describir_orden(mensaje):
    """Traduce un mensaje para RAPID a texto: "C3,X" -> "Dibujando cruz en C3".
    Entiende el formato del RAPID (C3,O / C3,X / C2,-,C1,C3) y el antiguo (C3,TOCADO;)."""
    partes = [p.strip() for p in mensaje.strip().rstrip(";").split(",")]
    # Formato del RAPID (Module1)
    if len(partes) == 2 and partes[1].upper() == "O":
        return f"Dibujando círculo en {partes[0]}"
    if len(partes) == 2 and partes[1].upper() == "X":
        return f"Dibujando cruz en {partes[0]}"
    if len(partes) == 4 and partes[1] == "-":
        return f"Dibujando cruz en {partes[0]} y tachando {partes[2]}–{partes[3]}"
    orden = partes[0].upper()
    if orden == "TABLERO" and len(partes) == 3:
        return f"Preparando tablero {partes[1]}×{partes[2]}"
    if orden == "FIN":
        return "Fin de partida"
    if orden == "STOP":
        return "Parando el robot"
    if len(partes) >= 2:
        casilla, resultado = partes[0], partes[1].upper()
        if resultado == "AGUA":
            return f"Dibujando punto en {casilla}"
        if resultado == "TOCADO":
            return f"Dibujando cruz en {casilla}"
        if resultado == "HUNDIDO":
            tachar = f" y tachando {partes[2]}–{partes[3]}" if len(partes) >= 4 else ""
            return f"Dibujando cruz en {casilla}{tachar}"
    return f"Ejecutando {mensaje.strip()}"


def mezclar(c1, c2, a):
    """Color entre c1 (a=0) y c2 (a=1). Tkinter no tiene transparencia, así que
    los efectos se «desvanecen» mezclándose con el color del mar."""
    a = max(0.0, min(1.0, a))
    rgb1 = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    rgb2 = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * a) for x, y in zip(rgb1, rgb2))


def dibujar_barco(cv, tipo, x, y, largo, ancho, horizontal=True, hundido=False, tags=()):
    """Dibuja un barco visto desde arriba. (x, y) es el extremo de popa sobre el
    eje del barco; la proa queda a la derecha (horizontal) o abajo (vertical).
    Se dibuja en coordenadas (u a lo largo, v a lo ancho) y p() las gira."""
    L, h, m = largo, ancho / 2, ancho * 0.15
    proa = L - m
    if hundido:
        casco, cubierta, detalle = "#5d4037", "#795548", "#3e2723"
    elif tipo == "Submarino":
        casco, cubierta, detalle = "#455a64", "#607d8b", "#263238"
    else:
        casco, cubierta, detalle = "#78909c", "#b0bec5", "#37474f"

    def p(u, v):
        return (x + u, y + v) if horizontal else (x + v, y + u)

    def poli(puntos, **kw):
        cv.create_polygon([k for u, v in puntos for k in p(u, v)], tags=tags, **kw)

    def linea(*puntos, **kw):
        cv.create_line([k for u, v in puntos for k in p(u, v)], tags=tags, **kw)

    def circulo(u, v, r, **kw):
        cx, cy = p(u, v)
        cv.create_oval(cx - r, cy - r, cx + r, cy + r, tags=tags, **kw)

    def rectangulo(u0, u1, mitad):
        poli([(u0, -mitad), (u1, -mitad), (u1, mitad), (u0, mitad)],
             fill=cubierta, outline=detalle)

    def casco_afilado(hc):
        poli([(m, -0.7 * hc), (m + 0.4 * hc, -hc), (proa - 2 * hc, -hc), (proa, 0),
              (proa - 2 * hc, hc), (m + 0.4 * hc, hc), (m, 0.7 * hc)],
             fill=casco, outline=detalle)

    def torreta(u, a_proa=True):
        r = h * 0.38
        d = 1 if a_proa else -1
        for v in (-r * 0.35, r * 0.35):     # dos cañones
            linea((u, v), (u + d * r * 2.2, v), fill=detalle, width=max(1, r * 0.35))
        circulo(u, 0, r, fill=cubierta, outline=detalle)

    if tipo == "Portaaviones":
        poli([(m, -h), (proa - 1.4 * h, -h), (proa, -0.3 * h), (proa, 0.4 * h),
              (proa - 0.8 * h, h), (m, h)], fill=casco, outline=detalle)
        linea((m + 0.3 * h, 0), (proa - 0.6 * h, 0), fill="white", dash=(6, 4), width=2)
        linea((m + 0.3 * h, 0.5 * h), (0.5 * L, -0.6 * h), fill="#cfd8dc")
        poli([(0.55 * L, 0.45 * h), (0.72 * L, 0.45 * h), (0.72 * L, 0.95 * h),
              (0.55 * L, 0.95 * h)], fill=cubierta, outline=detalle)   # isla
        circulo(0.635 * L, 0.7 * h, h * 0.12, fill=detalle, outline="")
    elif tipo == "Acorazado":
        casco_afilado(h)
        rectangulo(0.4 * L, 0.6 * L, 0.5 * h)
        circulo(0.5 * L, 0, h * 0.2, fill=detalle, outline="")        # chimenea
        torreta(0.2 * L, a_proa=False)
        torreta(0.7 * L)
        torreta(0.82 * L)
    elif tipo == "Crucero":
        casco_afilado(0.9 * h)
        rectangulo(0.38 * L, 0.56 * L, 0.45 * h)
        circulo(0.47 * L, 0, h * 0.18, fill=detalle, outline="")
        torreta(0.2 * L, a_proa=False)
        torreta(0.74 * L)
    elif tipo == "Submarino":
        linea((m + 0.3 * h, -0.85 * h), (m + 0.3 * h, 0.85 * h), fill=detalle, width=3)
        poli([(m, 0), (m + 0.6 * h, -0.7 * h), (proa - 1.4 * h, -0.7 * h), (proa, 0),
              (proa - 1.4 * h, 0.7 * h), (m + 0.6 * h, 0.7 * h)],
             smooth=True, fill=casco, outline=detalle)
        poli([(0.47 * L, 0), (0.5 * L, -0.3 * h), (0.6 * L, -0.3 * h), (0.66 * L, 0),
              (0.6 * L, 0.3 * h), (0.5 * L, 0.3 * h)],
             smooth=True, fill=cubierta, outline=detalle)              # torreta de mando
        circulo(0.57 * L, 0, h * 0.08, fill=detalle, outline="")       # periscopio
    else:   # Destructor (y cualquier tipo nuevo)
        casco_afilado(0.75 * h)
        rectangulo(0.32 * L, 0.5 * L, 0.35 * h)
        circulo(0.41 * L, 0, h * 0.14, fill=detalle, outline="")
        torreta(0.7 * L)


class Interfaz:
    def __init__(self, root, callbacks):
        self.root = root
        self.cb = callbacks
        self.tablero = None
        self.horizontal = True
        self.bloqueado = False
        self.celda = MAX_CELDA
        self._raton = None          # casilla bajo el ratón (vista previa al colocar)
        # Animaciones
        self._gen = 0               # cambia con cada tablero nuevo: corta animaciones viejas
        self._num_anim = 0          # animaciones en marcha
        self._contador_anim = 0
        self._animando = set()      # casillas cuyo disparo aún se está animando
        self._vistos = set()        # disparos ya animados
        self._pendientes = []       # funciones a llamar al acabar las animaciones
        # Panel de sistema
        self._robot_conectado = None
        self._timer_robot = None
        self._escuchando = False
        self._fin_escucha = 0.0
        self._fuente_nivel = None
        self._nivel_mostrado = 0.0
        self._completa = False
        root.title("Hundir la flota - Robot ABB")

        # --- Tablero ---
        # El tablero ocupa todo el espacio libre de la ventana: la zona crece con
        # ella y el canvas (centrado dentro) cambia el tamaño de celda para caber.
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)
        self.zona_tablero = tk.Frame(root, width=MARGEN + TAM_TABLERO + 10,
                                     height=MARGEN + TAM_TABLERO + 10)
        self.zona_tablero.grid(row=0, column=0, padx=10, pady=10, sticky="nsew")
        self.zona_tablero.bind("<Configure>", self._al_cambiar_tamano)
        self.canvas = tk.Canvas(self.zona_tablero, bg="white", highlightthickness=0)
        self.canvas.place(relx=0.5, rely=0.5, anchor="center")
        self.canvas.bind("<Button-1>", self._clic)
        self.canvas.bind("<Button-3>", lambda e: self._cambiar_orientacion())
        self.canvas.bind("<Motion>", self._mover_raton)
        self.canvas.bind("<Leave>", lambda e: self._mover_raton(None))

        panel = tk.Frame(root)
        panel.grid(row=0, column=1, sticky="ns", padx=10, pady=10)

        self.lbl_fase = tk.Label(panel, font=("Arial", 14, "bold"))
        self.lbl_fase.pack(anchor="w")
        self.lbl_estado = tk.Label(panel, font=("Arial", 11), fg="#444",
                                   wraplength=260, justify="left")
        self.lbl_estado.pack(anchor="w", pady=(0, 10))

        zona = tk.Frame(panel)        # aquí se alternan los controles de cada fase
        zona.pack(anchor="w", fill="x")

        # --- Controles de colocación ---
        self.frm_colocar = tk.Frame(zona)
        tk.Button(self.frm_colocar, text="⚙ Configurar partida…", width=22,
                  command=self._abrir_config).pack(pady=(0, 8))
        self.btn_orient = tk.Button(self.frm_colocar, width=22,
                                    command=self._cambiar_orientacion)
        self.btn_orient.pack(pady=2)
        tk.Button(self.frm_colocar, text="Aleatorio", width=22,
                  command=lambda: self._avisar("aleatorio")).pack(pady=2)
        tk.Button(self.frm_colocar, text="Borrar barcos", width=22,
                  command=lambda: self._avisar("borrar")).pack(pady=2)
        self.btn_empezar = tk.Button(self.frm_colocar, text="Empezar partida", width=22,
                                     bg="#4caf50", fg="white",
                                     command=lambda: self._avisar("empezar"))
        self.btn_empezar.pack(pady=(10, 2))

        # --- Controles de juego ---
        self.frm_juego = tk.Frame(zona)
        self.btn_voz = tk.Button(self.frm_juego, text="🎤 Escuchar", width=22,
                                 font=("Arial", 12), command=lambda: self._avisar("escuchar"))
        self.btn_voz.pack(pady=2)
        fila_txt = tk.Frame(self.frm_juego)
        fila_txt.pack(pady=4)
        self.entrada = tk.Entry(fila_txt, width=10, font=("Arial", 12))
        self.entrada.pack(side="left")
        self.entrada.bind("<Return>", lambda e: self._enviar_texto())
        self.btn_disparar = tk.Button(fila_txt, text="Disparar", command=self._enviar_texto)
        self.btn_disparar.pack(side="left", padx=4)
        self.var_mostrar = tk.BooleanVar(value=False)
        tk.Checkbutton(self.frm_juego, text="Mostrar barcos", variable=self.var_mostrar,
                       command=self._redibujar).pack(anchor="w")
        tk.Button(self.frm_juego, text="Nueva partida", width=22,
                  command=lambda: self._avisar("nueva_partida")).pack(pady=(10, 2))

        # --- Flota ---
        tk.Label(panel, text="Flota:").pack(anchor="w", pady=(10, 0))
        self.cv_flota = tk.Canvas(panel, width=260, height=40, bg="white",
                                  highlightthickness=1, highlightbackground="#ccc")
        self.cv_flota.pack(anchor="w")

        # --- Registro ---
        tk.Label(panel, text="Registro:").pack(anchor="w", pady=(10, 0))
        self.log = tk.Text(panel, width=34, height=8, state="disabled",
                           font=("Consolas", 10))
        self.log.pack(fill="both", expand=True)     # en pantalla completa se alarga

        self._crear_panel_sistema(root)
        self._parpadear_llamas()
        self._cola_hilos = queue.Queue()
        self._procesar_cola_hilos()

        root.bind("<F11>", lambda e: self.pantalla_completa())
        root.bind("<Escape>", lambda e: self.pantalla_completa(False))
        if EMPEZAR_EN_PANTALLA_COMPLETA:
            self.pantalla_completa(True)

    # ===================== PANEL DE SISTEMA (columna derecha) =====================
    def _crear_panel_sistema(self, root):
        sis = tk.Frame(root)
        sis.grid(row=0, column=2, sticky="n", padx=(0, 10), pady=10)
        titulo = ("Arial", 11, "bold")

        # --- Luces de conexión ---
        tk.Label(sis, text="Estado del sistema", font=titulo).pack(anchor="w")
        self._luces = {}
        for nombre, texto in (("robot", "Robot"), ("micro", "Micrófono"), ("voz", "Voz")):
            fila = tk.Frame(sis)
            fila.pack(anchor="w", fill="x", pady=1)
            cv = tk.Canvas(fila, width=16, height=16, highlightthickness=0)
            cv.pack(side="left", anchor="n", pady=2)
            punto = cv.create_oval(2, 2, 14, 14, fill=COLOR_LUZ[None], outline="#555")
            tk.Label(fila, text=texto, width=9, anchor="w",
                     font=("Arial", 10, "bold")).pack(side="left", anchor="n")
            detalle = tk.Label(fila, text="Sin información", fg="#666", font=("Arial", 9),
                               wraplength=150, justify="left", anchor="w")
            detalle.pack(side="left", anchor="n", pady=1)
            self._luces[nombre] = (cv, punto, detalle)
        self.btn_reconectar = tk.Button(sis, text="Reconectar robot", width=24,
                                        command=lambda: self._avisar("reconectar"))
        self.btn_reconectar.pack(anchor="w", pady=(4, 0))

        # --- Robot ---
        tk.Label(sis, text="Robot", font=titulo).pack(anchor="w", pady=(14, 0))
        self.lbl_robot = tk.Label(sis, text="Esperando orden", font=("Arial", 10, "bold"),
                                  fg=COLOR_ESTADO_ROBOT["esperando"], wraplength=240,
                                  justify="left", anchor="w")
        self.lbl_robot.pack(anchor="w", fill="x")
        tk.Label(sis, text="Último mensaje enviado a RAPID:", fg="#444",
                 font=("Arial", 9)).pack(anchor="w", pady=(6, 0))
        self.lbl_rapid = tk.Label(sis, text="—", font=("Consolas", 12, "bold"),
                                  bg="#263238", fg="#80cbc4", anchor="w", padx=8, pady=4,
                                  width=24)
        self.lbl_rapid.pack(anchor="w")
        self.lbl_respuesta = tk.Label(sis, text="", fg="#666", font=("Arial", 9))
        self.lbl_respuesta.pack(anchor="w")

        # --- Reconocimiento de voz ---
        tk.Label(sis, text="Reconocimiento de voz", font=titulo).pack(anchor="w", pady=(14, 0))
        self.lbl_oido = tk.Label(sis, text="Aún no se ha escuchado nada.", fg="#666",
                                 font=("Arial", 10), wraplength=240, justify="left",
                                 anchor="w")
        self.lbl_oido.pack(anchor="w", fill="x")
        fila_vol = tk.Frame(sis)
        fila_vol.pack(anchor="w", pady=(6, 0))
        tk.Label(fila_vol, text="Volumen", font=("Arial", 9), width=8,
                 anchor="w").pack(side="left")
        self.cv_volumen = tk.Canvas(fila_vol, width=170, height=14, bg="#eceff1",
                                    highlightthickness=1, highlightbackground="#b0bec5")
        self.cv_volumen.pack(side="left")
        self.lbl_cuenta = tk.Label(sis, text="Micrófono en reposo", fg="#666",
                                   font=("Arial", 10))
        self.lbl_cuenta.pack(anchor="w", pady=(2, 0))

        # --- Parada ---
        self.btn_parar = tk.Button(sis, text="PARAR PARTIDA (STOP)", width=24,
                                   font=("Arial", 11, "bold"), bg="#c62828", fg="white",
                                   activebackground="#b71c1c", activeforeground="white",
                                   command=lambda: self._avisar("parar"))
        self.btn_parar.pack(anchor="w", pady=(18, 0))
        tk.Label(sis, text="Envía STOP al robot y detiene la partida.", fg="#666",
                 font=("Arial", 9)).pack(anchor="w")

        # --- Pantalla completa ---
        self.btn_completa = tk.Button(sis, text="⛶ Pantalla completa (F11)", width=24,
                                      command=self.pantalla_completa)
        self.btn_completa.pack(anchor="w", pady=(18, 0))

    # ---------------- pantalla completa ----------------
    def pantalla_completa(self, activar=None):
        """Activa (True), quita (False) o alterna (None) la pantalla completa."""
        self._completa = (not self._completa) if activar is None else activar
        self.root.attributes("-fullscreen", self._completa)
        self.btn_completa.config(text="⛶ Salir de pantalla completa (Esc)" if self._completa
                                 else "⛶ Pantalla completa (F11)")

    # ---------------- luces ----------------
    def luz(self, nombre, ok, detalle=""):
        """Pone la luz "robot", "micro" o "voz" en verde (True), rojo (False) o gris (None)."""
        if nombre not in self._luces:
            return
        cv, punto, lbl = self._luces[nombre]
        cv.itemconfig(punto, fill=COLOR_LUZ[ok])
        detalle = str(detalle or ("Listo" if ok else "No disponible"))
        lbl.config(text=detalle if len(detalle) <= 110 else detalle[:107] + "…",
                   fg="#2e7d32" if ok else ("#c62828" if ok is False else "#666"))
        if nombre == "robot":
            self._robot_conectado = ok

    # ---------------- estado del robot ----------------
    def evento_robot(self, evento, dato=""):
        if self._timer_robot is not None:
            self.root.after_cancel(self._timer_robot)
            self._timer_robot = None
        color = COLOR_ESTADO_ROBOT.get(evento, "#444")

        if evento == "enviando":
            texto = describir_orden(dato) + "…"
            self._mostrar_rapid(dato, "Esperando respuesta del robot…")
        elif evento == "simulado":
            texto = f"Simulación: {describir_orden(dato).lower()}"
            self._mostrar_rapid(dato, "No enviado (robot sin conectar)")
            self._volver_a_espera()
        elif evento == "ok":
            texto = "OK recibido"
            self.lbl_respuesta.config(text=f"Respuesta del robot: {dato or 'OK'}")
            self._volver_a_espera()
        elif evento == "error":
            texto = f"Error: {dato}"
            self.lbl_respuesta.config(text="Sin respuesta del robot")
            self.luz("robot", False, f"Conexión perdida ({dato})")
        elif evento == "stop":
            texto = "STOP enviado · partida detenida"
            self._mostrar_rapid(dato or "STOP", "Conexión cerrada tras el STOP")
        else:   # "esperando"
            texto = ("Esperando orden" if self._robot_conectado is not False
                     else "Modo simulación · esperando orden")
            color = (COLOR_ESTADO_ROBOT["esperando"] if self._robot_conectado is not False
                     else COLOR_ESTADO_ROBOT["simulado"])
        self.lbl_robot.config(text=texto, fg=color)

    def _mostrar_rapid(self, mensaje, respuesta):
        self.lbl_rapid.config(text=mensaje.strip() or "—")
        self.lbl_respuesta.config(text=respuesta)

    def _volver_a_espera(self):
        def esperar():
            self._timer_robot = None
            self.evento_robot("esperando")
        self._timer_robot = self.root.after(MS_VOLVER_A_ESPERA, esperar)

    # ---------------- escucha: volumen, cuenta atrás y lo entendido ----------------
    def empezar_escucha(self, segundos, nivel=None):
        self._escuchando = True
        self._fin_escucha = time.time() + segundos
        self._fuente_nivel = nivel
        self._nivel_mostrado = 0.0
        self.lbl_oido.config(text="Escuchando…", fg="#444")
        self._tic_escucha()

    def terminar_escucha(self):
        self._escuchando = False
        self._nivel_mostrado = 0.0
        self._dibujar_volumen(0.0)
        self.lbl_cuenta.config(text="Micrófono en reposo", fg="#666")
        if self.lbl_oido.cget("text") == "Escuchando…":     # acabó sin resultado
            self.lbl_oido.config(text="Escucha terminada sin casilla.", fg="#666")

    def mostrar_oido(self, dicho, casilla=None, motivo=None):
        """motivo: por qué no se acepta lo oído (p. ej. "confianza insuficiente")."""
        dicho = (dicho or "").strip()
        if not dicho or dicho == "[unk]":
            self.lbl_oido.config(text="No he entendido ninguna casilla.", fg="#c62828")
        elif motivo:
            self.lbl_oido.config(text=f"Has dicho: «{dicho}» → no aceptado ({motivo})",
                                 fg="#ef6c00")
        elif casilla:
            self.lbl_oido.config(text=f"Has dicho: «{dicho}» → {casilla}", fg="#2e7d32")
        else:
            self.lbl_oido.config(text=f"Has dicho: «{dicho}» → no es una casilla válida",
                                 fg="#c62828")

    def _tic_escucha(self):
        if not self._escuchando:
            return
        nivel = 0.0
        if self._fuente_nivel is not None:
            try:
                nivel = max(0.0, min(1.0, float(self._fuente_nivel() or 0.0)))
            except Exception:
                nivel = 0.0
        # Sube rápido y baja despacio, para que la barra no tiemble
        self._nivel_mostrado = max(nivel, self._nivel_mostrado * 0.85)
        self._dibujar_volumen(self._nivel_mostrado)
        quedan = max(0, math.ceil(self._fin_escucha - time.time()))
        self.lbl_cuenta.config(text=f"Escuchando… quedan {quedan} s",
                               fg="#c62828" if quedan <= 3 else "#1565c0")
        self.root.after(MS_ESCUCHA, self._tic_escucha)

    def _dibujar_volumen(self, nivel):
        cv = self.cv_volumen
        cv.delete("all")
        ancho, alto = int(cv.cget("width")), int(cv.cget("height"))
        if nivel > 0:
            color = "#43a047" if nivel < 0.6 else ("#fb8c00" if nivel < 0.85 else "#e53935")
            cv.create_rectangle(0, 0, ancho * nivel, alto, fill=color, outline="")
        for k in range(1, 10):          # marcas cada 10 %
            cv.create_line(ancho * k / 10, alto - 4, ancho * k / 10, alto, fill="#90a4ae")

    # ===================== MÉTODOS PÚBLICOS =====================
    def actualizar(self, tablero):
        """Redibuja todo a partir del estado del tablero."""
        if tablero is not self.tablero:
            self._nuevo_tablero(tablero)
        self.tablero = tablero
        if tablero.fase == "colocacion":
            self.frm_juego.pack_forget()
            self.frm_colocar.pack(anchor="w")
            self.lbl_fase.config(text="Colocación de barcos")
            largo = tablero.siguiente_barco()
            if largo is not None:
                n = len(tablero.barcos) + 1
                self.mostrar_mensaje(f"Coloca el {tablero.siguiente_tipo()} ({largo} "
                                     f"casillas), barco {n} de {len(tablero.lista_barcos)}. "
                                     "Clic derecho: girar.")
            else:
                self.mostrar_mensaje("Todos los barcos colocados.")
            self.btn_orient.config(text="Orientación: " +
                                   ("Horizontal ↔" if self.horizontal else "Vertical ↕"))
            self.btn_empezar.config(
                state="normal" if tablero.colocacion_completa() else "disabled")
        else:
            self.frm_colocar.pack_forget()
            self.frm_juego.pack(anchor="w")
            self.lbl_fase.config(text="Partida en juego" if tablero.fase == "juego"
                                 else "Partida terminada")
        self._animar_disparos_nuevos()
        self._actualizar_botones()
        self._redibujar()

    def mostrar_mensaje(self, texto):
        self.lbl_estado.config(text=texto)

    def escribir_log(self, texto):
        self.log.config(state="normal")
        self.log.insert("end", texto + "\n")
        self.log.see("end")
        self.log.config(state="disabled")

    def limpiar_log(self):
        self.log.config(state="normal")
        self.log.delete("1.0", "end")
        self.log.config(state="disabled")

    def bloquear(self, si=True):
        """Impide nuevos disparos (robot dibujando, escuchando...)."""
        self.bloqueado = si
        self._actualizar_botones()

    def aviso(self, titulo, texto):
        messagebox.showinfo(titulo, texto)

    def cuando_acabe_animacion(self, funcion):
        if self._num_anim == 0:
            self.root.after(0, funcion)
        else:
            self._pendientes.append(funcion)

    def en_hilo_interfaz(self, funcion, *args):
        """Se puede llamar desde cualquier hilo: la función se ejecuta en el de la
        ventana. Usa una cola (queue es segura entre hilos) en vez de root.after,
        que desde otro hilo falla si Tcl está compilado sin soporte de hilos."""
        self._cola_hilos.put((funcion, args))

    def _procesar_cola_hilos(self):
        while True:
            try:
                funcion, args = self._cola_hilos.get_nowait()
            except queue.Empty:
                break
            try:
                funcion(*args)
            except Exception as e:
                print(f"[INTERFAZ] Error en {getattr(funcion, '__name__', funcion)}: {e}")
        self.root.after(MS_COLA_HILOS, self._procesar_cola_hilos)


    def _avisar(self, nombre, *args):
        funcion = self.cb.get(nombre)
        if funcion:
            funcion(*args)

    def _nuevo_tablero(self, tablero):
        """Cancela las animaciones del tablero anterior y ajusta el tamaño."""
        self._gen += 1
        self._num_anim = 0
        self._pendientes = []
        self._animando.clear()
        self._vistos = set(tablero.disparos)
        self.canvas.delete("anim")
        self._aplicar_celda(tablero, self._tamano_celda(tablero))

    def _tamano_celda(self, tablero):
        """Celda más grande con la que el tablero cabe en el espacio disponible."""
        ancho, alto = self.zona_tablero.winfo_width(), self.zona_tablero.winfo_height()
        if ancho <= 1:              # la ventana aún no se ha dibujado: tamaño inicial
            return min(MAX_CELDA, TAM_TABLERO // max(tablero.filas, tablero.columnas))
        celda = min((ancho - MARGEN - 10) // tablero.columnas,
                    (alto - MARGEN - 10) // tablero.filas)
        return max(MIN_CELDA, min(MAX_CELDA_AMPLIADA, celda))

    def _aplicar_celda(self, tablero, celda):
        self.celda = celda
        self.canvas.config(width=MARGEN + tablero.columnas * celda + 10,
                           height=MARGEN + tablero.filas * celda + 10)

    def _al_cambiar_tamano(self, evento):
        """La ventana ha cambiado de tamaño (o se ha puesto en pantalla completa)."""
        t = self.tablero
        if t is None:
            return
        celda = self._tamano_celda(t)
        if celda != self.celda:
            self._aplicar_celda(t, celda)
            self._redibujar()

    def _actualizar_botones(self):
        activo = (not self.bloqueado and self.tablero is not None
                  and self.tablero.fase == "juego")
        estado = "normal" if activo else "disabled"
        for widget in (self.btn_voz, self.btn_disparar, self.entrada):
            widget.config(state=estado)
        # STOP: durante la partida, y también mientras el robot sigue ocupado
        en_juego = self.tablero is not None and self.tablero.fase == "juego"
        self.btn_parar.config(state="normal" if en_juego or self.bloqueado else "disabled")
        self.btn_reconectar.config(state="disabled" if self.bloqueado else "normal")

    def _abrir_config(self):
        if self.tablero is not None:
            DialogoConfig(self.root, self.tablero,
                          lambda *config: self._avisar("configurar", *config))

    def _cambiar_orientacion(self):
        if self.tablero is not None and self.tablero.fase == "colocacion":
            self.horizontal = not self.horizontal
            self.actualizar(self.tablero)

    def _enviar_texto(self):
        texto = self.entrada.get()
        self.entrada.delete(0, "end")
        if texto.strip():
            self._avisar("texto", texto)

    def _casilla(self, evento):
        """Casilla (f, c) bajo el ratón, o None si está fuera del tablero."""
        t = self.tablero
        x, y = evento.x - MARGEN, evento.y - MARGEN
        f, c = int(y // self.celda), int(x // self.celda)
        if t is None or x < 0 or y < 0 or not (0 <= f < t.filas and 0 <= c < t.columnas):
            return None
        return f, c

    def _clic(self, evento):
        casilla = self._casilla(evento)
        if casilla is None or self.bloqueado:
            return
        if self.tablero.fase == "colocacion":
            self._avisar("colocar", *casilla, self.horizontal)
        elif self.tablero.fase == "juego":
            self._avisar("disparar", *casilla)   # el clic también dispara (útil para pruebas)

    def _mover_raton(self, evento):
        casilla = self._casilla(evento) if evento else None
        if casilla != self._raton:
            self._raton = casilla
            self._dibujar_fantasma()

    def _centro(self, f, c):
        return (MARGEN + c * self.celda + self.celda / 2,
                MARGEN + f * self.celda + self.celda / 2)

    # ---------------- dibujo del tablero ----------------
    def _redibujar(self):
        cv = self.canvas
        cv.delete("tablero")
        t = self.tablero
        if t is None:
            return
        s = self.celda
        fuente = ("Arial", max(9, s // 5), "bold")
        tags = ("tablero",)

        # Etiquetas y mar
        for c in range(t.columnas):
            cv.create_text(MARGEN + c * s + s / 2, MARGEN / 2, text=str(c + 1),
                           font=fuente, tags=tags)
        for f in range(t.filas):
            cv.create_text(MARGEN / 2, MARGEN + f * s + s / 2, text=LETRAS[f],
                           font=fuente, tags=tags)
            for c in range(t.columnas):
                x0, y0 = MARGEN + c * s, MARGEN + f * s
                cv.create_rectangle(x0, y0, x0 + s, y0 + s, fill=COLOR_MAR,
                                    outline=COLOR_REJILLA, tags=tags)
                if (f + 2 * c) % 3 == 0:        # alguna ola suelta de adorno
                    cv.create_line(x0 + 0.15 * s, y0 + 0.78 * s, x0 + 0.25 * s, y0 + 0.72 * s,
                                   x0 + 0.35 * s, y0 + 0.78 * s, x0 + 0.45 * s, y0 + 0.72 * s,
                                   smooth=True, fill=COLOR_OLA, width=2, tags=tags)

        # Barcos (los hundidos siempre; el resto si se pueden ver)
        mostrar_barcos = t.fase != "juego" or self.var_mostrar.get()
        for barco in t.barcos:
            hundido = barco in t.hundidos and not any(p in self._animando for p in barco)
            if mostrar_barcos or hundido:
                self._dibujar_barco_tablero(barco, t.tipo_de(barco), hundido, tags)

        # Disparos: ondas = agua, llamas = tocado
        for (f, c), res in t.disparos.items():
            if (f, c) in self._animando:
                continue                    # se dibuja al acabar su animación
            x, y = self._centro(f, c)
            if res == "agua":
                for r in (0.28 * s, 0.15 * s):
                    cv.create_oval(x - r, y - r, x + r, y + r, outline=COLOR_AGUA,
                                   width=2, tags=tags)
                cv.create_oval(x - 3, y - 3, x + 3, y + 3, fill=COLOR_AGUA, outline="",
                               tags=tags)
            else:
                self._dibujar_llama(x, y)

        self._dibujar_fantasma()
        cv.tag_raise("anim")
        self._dibujar_flota()

    def _dibujar_barco_tablero(self, barco, tipo, hundido, tags):
        s = self.celda
        f0, c0 = barco[0]
        horizontal = len(barco) == 1 or barco[1][0] == f0
        if horizontal:
            x, y = MARGEN + c0 * s, MARGEN + f0 * s + s / 2
        else:
            x, y = MARGEN + c0 * s + s / 2, MARGEN + f0 * s
        dibujar_barco(self.canvas, tipo, x, y, len(barco) * s, s * 0.62,
                      horizontal, hundido, tags)

    def _dibujar_llama(self, x, y):
        cv, s = self.canvas, self.celda
        cv.create_oval(x - 0.32 * s, y + 0.08 * s, x + 0.32 * s, y + 0.3 * s,
                       fill="#4e342e", outline="", tags=("tablero",))     # quemadura
        forma = [(0, -1.0), (0.42, -0.15), (0.5, 0.3), (0.28, 0.6),
                 (-0.28, 0.6), (-0.5, 0.3), (-0.42, -0.15)]
        for escala, color, dy, etiqueta in ((1.0, COLORES_LLAMA[0], 0, "llama"),
                                            (0.65, COLORES_LLAMA_MEDIA[0], 0.07, "llama_media"),
                                            (0.35, "#ffee58", 0.13, "llama_centro")):
            k = escala * s * 0.38
            cv.create_polygon([n for u, v in forma for n in (x + u * k, y + dy * s + v * k)],
                              smooth=True, fill=color, outline="",
                              tags=("tablero", etiqueta))

    def _parpadear_llamas(self):
        cv = self.canvas
        for item in cv.find_withtag("llama"):
            cv.itemconfig(item, fill=random.choice(COLORES_LLAMA))
        for item in cv.find_withtag("llama_media"):
            cv.itemconfig(item, fill=random.choice(COLORES_LLAMA_MEDIA))
        self.root.after(140, self._parpadear_llamas)

    def _dibujar_fantasma(self):
        """Vista previa del barco que se va a colocar bajo el ratón."""
        cv = self.canvas
        cv.delete("fantasma")
        t = self.tablero
        if t is None or t.fase != "colocacion" or self._raton is None:
            return
        largo = t.siguiente_barco()
        if largo is None:
            return
        f, c = self._raton
        s = self.celda
        celdas = t.celdas_libres(f, c, largo, self.horizontal)
        if celdas is None:          # no cabe: casillas en rojo
            celdas = [(f, c + i) if self.horizontal else (f + i, c) for i in range(largo)]
            color = "#e53935"
        else:
            color = "#43a047"
        for ff, cc in celdas:
            if ff < t.filas and cc < t.columnas:
                x0, y0 = MARGEN + cc * s, MARGEN + ff * s
                cv.create_rectangle(x0, y0, x0 + s, y0 + s, fill=color, stipple="gray25",
                                    outline=color, width=2, tags=("fantasma",))
        if color == "#43a047":
            self._dibujar_barco_tablero(celdas, t.siguiente_tipo(), False, ("fantasma",))

    def _dibujar_flota(self):
        """Lista de barcos del panel: siguiente a colocar / hundidos."""
        cv, t = self.cv_flota, self.tablero
        cv.delete("all")
        alto_fila, s = 26, 17
        hundidos = {t.barcos.index(b) for b in t.hundidos}
        for i, (tipo, largo) in enumerate(t.lista_barcos):
            y = 6 + i * alto_fila + alto_fila / 2
            hundido = i in hundidos and not any(p in self._animando for p in t.barcos[i])
            dibujar_barco(cv, tipo, 8, y, largo * s, s * 0.7, hundido=hundido)
            texto, color, fuente = f"{tipo} ({largo})", "#222", ("Arial", 10)
            if t.fase == "colocacion":
                if i < len(t.barcos):
                    texto += "  ✓"
                elif i == len(t.barcos):
                    texto, fuente = "▶ " + texto, ("Arial", 10, "bold")
                else:
                    color = "#888"
            elif hundido:
                color = "#999"
            x_texto = 8 + 5 * s + 10
            item = cv.create_text(x_texto, y, text=texto, anchor="w", fill=color, font=fuente)
            if hundido:
                x0, _, x1, _ = cv.bbox(item)
                cv.create_line(x0, y, x1, y, fill="#c62828", width=2)
        cv.config(height=12 + len(t.lista_barcos) * alto_fila)

    # ---------------- animaciones ----------------
    def _animar_disparos_nuevos(self):
        t = self.tablero
        for casilla, res in t.disparos.items():
            if casilla in self._vistos:
                continue
            self._vistos.add(casilla)
            barco = next((b for b in t.hundidos if casilla in b), None)
            resultado = "agua" if res == "agua" else ("hundido" if barco else "tocado")
            self._animar_disparo(*casilla, resultado, barco)

    def _animar(self, dibujo, al_terminar=None, retraso=0):
        """Llama a dibujo(fotograma, etiqueta) cada MS_FOTOGRAMA ms hasta que
        devuelva False. Antes de cada fotograma se borra el anterior."""
        gen = self._gen
        self._contador_anim += 1
        etiqueta = f"anim{self._contador_anim}"
        self._num_anim += 1

        def paso(i):
            if gen != self._gen:            # el tablero ha cambiado
                return
            self.canvas.delete(etiqueta)
            if dibujo(i, (etiqueta, "anim")):
                self.root.after(MS_FOTOGRAMA, paso, i + 1)
                return
            self.canvas.delete(etiqueta)
            self._num_anim -= 1
            if al_terminar:
                al_terminar()
            if self._num_anim == 0:
                self._redibujar()
                pendientes, self._pendientes = self._pendientes, []
                for funcion in pendientes:
                    funcion()

        self.root.after(retraso, paso, 0)

    def _animar_disparo(self, f, c, resultado, barco):
        """Proyectil que cae y luego chapoteo o explosión (y más explosiones
        a lo largo del barco si se hunde)."""
        x, y = self._centro(f, c)
        self._animando.add((f, c))

        def fin():
            self._animando.discard((f, c))
            self._redibujar()

        def impacto():
            if resultado == "agua":
                self._animar(self._chapoteo(x, y), fin)
                return
            self._animar(self._explosion(x, y, 1.0), fin)
            if resultado == "hundido":
                otras = [p for p in barco if p != (f, c)]
                for k, p in enumerate(otras):
                    self._animar(self._explosion(*self._centro(*p), 0.75),
                                 retraso=250 + 130 * k)

        self._animar(self._proyectil(x, y), impacto)

    def _proyectil(self, x, y):
        cv, s = self.canvas, self.celda
        n = 12
        ancho = int(cv.cget("width"))
        x0 = x + 1.5 * s if x + 1.5 * s < ancho else x - 1.5 * s
        y0 = max(4, y - 3 * s)

        def posicion(p):
            return (x0 + (x - x0) * p,
                    y0 + (y - y0) * p - math.sin(math.pi * p) * s * 0.6)

        def dibujo(i, tags):
            p = i / n
            r = s * (0.06 + 0.14 * p)               # sombra que crece al acercarse
            cv.create_oval(x - r, y - r * 0.5, x + r, y + r * 0.5, fill="#78909c",
                           outline="", stipple="gray50", tags=tags)
            px, py = posicion(p)
            cv.create_line(*posicion(max(0, p - 0.25)), px, py, fill="#b0bec5",
                           width=2, tags=tags)      # estela
            rp = s * (0.07 + 0.07 * (1 - p))
            cv.create_oval(px - rp, py - rp, px + rp, py + rp, fill="#263238",
                           outline="", tags=tags)
            return i < n

        return dibujo

    def _chapoteo(self, x, y):
        cv, s = self.canvas, self.celda
        n = 26
        # gotas: (ángulo, velocidad horizontal, velocidad hacia arriba)
        gotas = [(random.uniform(0, 2 * math.pi), random.uniform(0.015, 0.045) * s,
                  random.uniform(0.06, 0.11) * s) for _ in range(16)]
        gravedad = 0.009 * s

        def dibujo(i, tags):
            for retraso in (0, 4, 8):               # ondas que se abren
                t = i - retraso
                if t >= 0:
                    r = s * (0.1 + 0.03 * t)
                    cv.create_oval(x - r, y - r * 0.8, x + r, y + r * 0.8, width=2,
                                   outline=mezclar("#0d47a1", COLOR_MAR, t / (n - 8)),
                                   tags=tags)
            if i < 10:                              # columna de agua
                alto = s * 0.6 * math.sin(math.pi * i / 10)
                cv.create_oval(x - 0.12 * s, y - alto, x + 0.12 * s, y + 0.05 * s,
                               fill="#e3f2fd", outline="#64b5f6", tags=tags)
            for angulo, vh, vz in gotas:            # gotas en parábola
                z = vz * i - gravedad * i * i / 2
                if z >= 0:
                    gx = x + math.cos(angulo) * vh * i
                    gy = y + math.sin(angulo) * vh * i * 0.8 - z
                    r = s * 0.035
                    cv.create_oval(gx - r, gy - r, gx + r, gy + r, fill="#42a5f5",
                                   outline="#0d47a1", tags=tags)
            return i < n

        return dibujo

    def _explosion(self, x, y, escala):
        cv, s = self.canvas, self.celda * escala
        n = 30
        bolas = [(random.uniform(-0.15, 0.15) * s, random.uniform(-0.15, 0.15) * s,
                  random.uniform(0.6, 1.0)) for _ in range(5)]
        chispas = [(random.uniform(0, 2 * math.pi), random.uniform(0.04, 0.09) * s)
                   for _ in range(14)]
        humos = [(random.uniform(-0.2, 0.2) * s, random.randint(6, 10),
                  random.uniform(0.02, 0.04) * s) for _ in range(4)]

        def dibujo(i, tags):
            if i < 8:                               # onda expansiva
                r = s * (0.2 + 0.12 * i)
                cv.create_oval(x - r, y - r, x + r, y + r, width=3,
                               outline=mezclar("#fff59d", COLOR_MAR, i / 8), tags=tags)
            for dx, retraso, velocidad in humos:    # humo que sube y se disipa
                t = i - retraso
                if t >= 0:
                    r = s * (0.12 + 0.02 * t)
                    hx, hy = x + dx, y - velocidad * t
                    cv.create_oval(hx - r, hy - r, hx + r, hy + r, outline="",
                                   fill=mezclar("#424242", "#cfd8dc", t / (n - retraso)),
                                   tags=tags)
            if i < 16:                              # bola de fuego
                a = i / 16
                crece = (0.25 + 0.35 * min(1, i / 4)) * (1 - 0.5 * a)
                for dx, dy, factor in bolas:
                    r = s * factor * crece
                    cv.create_oval(x + dx - r, y + dy - r, x + dx + r, y + dy + r,
                                   fill=mezclar("#ff6f00", "#b71c1c", a), outline="",
                                   tags=tags)
                r = s * 0.5 * crece
                cv.create_oval(x - r, y - r, x + r, y + r, outline="",
                               fill=mezclar("#ffff8d", "#ff6f00", a), tags=tags)
            if i < 3:                               # destello
                r = s * 0.45
                cv.create_oval(x - r, y - r, x + r, y + r, fill="white", outline="",
                               tags=tags)
            if i < 18:                              # chispas
                for angulo, velocidad in chispas:
                    d = velocidad * i
                    cx = x + math.cos(angulo) * d
                    cy = y + math.sin(angulo) * d + 0.004 * s * i * i
                    r = s * 0.03
                    cv.create_oval(cx - r, cy - r, cx + r, cy + r, outline="",
                                   fill=mezclar("#ffeb3b", "#d84315", i / 18), tags=tags)
            return i < n

        return dibujo


class DialogoConfig(tk.Toplevel):
    """Ventana para elegir tamaño del tablero y barcos (con sus límites)."""

    def __init__(self, padre, tablero, al_aceptar):
        super().__init__(padre)
        self.title("Configurar partida")
        self.transient(padre)
        self.attributes("-topmost", True)   # que no quede detrás en pantalla completa
        self.resizable(False, False)
        self.al_aceptar = al_aceptar

        cuerpo = tk.Frame(self, padx=14, pady=12)
        cuerpo.pack()

        tk.Label(cuerpo, text="Tamaño del tablero", font=("Arial", 11, "bold")
                 ).grid(row=0, column=0, columnspan=3, sticky="w")
        fila_tam = tk.Frame(cuerpo)
        fila_tam.grid(row=1, column=0, columnspan=3, sticky="w", pady=(2, 10))
        self.var_filas = tk.IntVar(value=tablero.filas)
        self.var_columnas = tk.IntVar(value=tablero.columnas)
        tk.Label(fila_tam, text="Filas").pack(side="left")
        tk.Spinbox(fila_tam, from_=MIN_LADO, to=MAX_LADO, width=3, state="readonly",
                   textvariable=self.var_filas).pack(side="left", padx=(4, 12))
        tk.Label(fila_tam, text="Columnas").pack(side="left")
        tk.Spinbox(fila_tam, from_=MIN_LADO, to=MAX_LADO, width=3, state="readonly",
                   textvariable=self.var_columnas).pack(side="left", padx=4)
        tk.Label(fila_tam, text=f"({MIN_LADO} a {MAX_LADO})", fg="#777").pack(side="left")

        tk.Label(cuerpo, text=f"Barcos (máx. {MAX_POR_TIPO} por tipo, {MAX_BARCOS} en total)",
                 font=("Arial", 11, "bold")).grid(row=2, column=0, columnspan=3, sticky="w")
        self.vars_barcos = {}
        s = 18
        for i, (tipo, largo) in enumerate(TIPOS_BARCO.items(), start=3):
            icono = tk.Canvas(cuerpo, width=5 * s + 6, height=s + 4, bg="white",
                              highlightthickness=0)
            icono.grid(row=i, column=0, pady=2, sticky="w")
            dibujar_barco(icono, tipo, 3, (s + 4) / 2, largo * s, s * 0.7)
            tk.Label(cuerpo, text=f"{tipo} ({largo} casillas)").grid(
                row=i, column=1, sticky="w", padx=8)
            var = tk.IntVar(value=tablero.flota.get(tipo, 0))
            tk.Spinbox(cuerpo, from_=0, to=MAX_POR_TIPO, width=3, state="readonly",
                       textvariable=var).grid(row=i, column=2)
            self.vars_barcos[tipo] = var

        fila = 3 + len(TIPOS_BARCO)
        self.lbl_resumen = tk.Label(cuerpo, fg="#444", justify="left")
        self.lbl_resumen.grid(row=fila, column=0, columnspan=3, sticky="w", pady=(10, 0))
        self.lbl_error = tk.Label(cuerpo, fg="#c62828", wraplength=330, justify="left")
        self.lbl_error.grid(row=fila + 1, column=0, columnspan=3, sticky="w")

        botones = tk.Frame(cuerpo)
        botones.grid(row=fila + 2, column=0, columnspan=3, sticky="e", pady=(10, 0))
        tk.Button(botones, text="Cancelar", command=self.destroy).pack(side="left", padx=4)
        self.btn_aceptar = tk.Button(botones, text="Aceptar", bg="#4caf50", fg="white",
                                     command=self._aceptar)
        self.btn_aceptar.pack(side="left")

        for var in (self.var_filas, self.var_columnas, *self.vars_barcos.values()):
            var.trace_add("write", lambda *_: self._comprobar())
        self._comprobar()

        self.wait_visibility()
        self.grab_set()             # ventana modal

    def _config(self):
        flota = {t: v.get() for t, v in self.vars_barcos.items() if v.get() > 0}
        return self.var_filas.get(), self.var_columnas.get(), flota

    def _comprobar(self):
        filas, columnas, flota = self._config()
        total = sum(flota.values())
        casillas = sum(TIPOS_BARCO[t] * n for t, n in flota.items())
        limite = int(MAX_OCUPACION * filas * columnas)
        self.lbl_resumen.config(text=f"{total} barcos · ocupan {casillas} de "
                                     f"{filas * columnas} casillas (máximo {limite})")
        error = validar_config(filas, columnas, flota)
        self.lbl_error.config(text=error or "")
        self.btn_aceptar.config(state="disabled" if error else "normal")

    def _aceptar(self):
        config = self._config()
        self.destroy()
        self.al_aceptar(*config)


# =========== PRUEBA DE LA INTERFAZ SIN MAIN, VOZ NI ROBOT ===========
# Hace de "main" mínimo para probar la ventana. El robot solo imprime por
# consola. Puede servir de punto de partida para main.py.
if __name__ == "__main__":
    from main import Tablero, nombre_casilla, casilla_desde_nombre

    TEXTOS = {"agua": "Agua", "tocado": "¡Tocado!", "hundido": "¡Tocado y hundido!"}
    partida = {"tablero": Tablero()}

    def tablero():
        return partida["tablero"]

    def configurar(filas, columnas, flota):
        partida["tablero"] = Tablero(filas, columnas, flota)
        ui.limpiar_log()
        ui.actualizar(tablero())

    def colocar(f, c, horizontal):
        if tablero().colocar_barco(f, c, horizontal):
            ui.actualizar(tablero())
        else:
            ui.mostrar_mensaje("No cabe ahí. Prueba otra casilla u orientación.")

    def aleatorio():
        tablero().colocar_aleatorio()
        ui.actualizar(tablero())

    def borrar():
        tablero().borrar_barcos()
        ui.actualizar(tablero())

    def empezar():
        if tablero().empezar():
            ui.escribir_log("=== Empieza la partida ===")
            ui.actualizar(tablero())
            ui.mostrar_mensaje("Escribe una casilla (ej. B3) o haz clic en el tablero.")

    def robot_simulado(mensaje, al_terminar=None):
        """Imita al robot: «enviando» y, 1,5 s después, «OK»."""
        print(f"[ROBOT simulado] -> {mensaje}")
        ui.bloquear(True)
        ui.evento_robot("enviando", mensaje)

        def ok():
            if partida["detenida"]:
                return
            ui.evento_robot("ok", "OK")
            ui.bloquear(False)
            if al_terminar:
                al_terminar()
        root.after(1500, ok)

    def disparar(f, c):
        if ui.bloqueado:
            return
        resultado, barco = tablero().disparar(f, c)
        nombre = nombre_casilla(f, c)
        if resultado == "repetida":
            ui.mostrar_mensaje(f"{nombre} ya se había disparado.")
            return
        if resultado == "invalido":
            return
        ui.escribir_log(f"{nombre}: {TEXTOS[resultado]}")
        ui.mostrar_mensaje(f"{nombre}: {TEXTOS[resultado]}")
        ui.actualizar(tablero())
        if resultado == "hundido":
            mensaje = f"{nombre},HUNDIDO,{nombre_casilla(*barco[0])},{nombre_casilla(*barco[-1])};"
        else:
            mensaje = f"{nombre},{resultado.upper()};"
        robot_simulado(mensaje, terminar if tablero().fase == "fin" else None)

    def terminar():
        n = tablero().num_disparos()
        ui.escribir_log(f"=== Fin: {n} disparos ===")
        ui.mostrar_mensaje(f"¡Flota hundida en {n} disparos!")
        ui.cuando_acabe_animacion(
            lambda: ui.aviso("Fin", f"¡Has hundido toda la flota en {n} disparos!"))

    def texto(t):
        casilla = casilla_desde_nombre(t, tablero().filas, tablero().columnas)
        if casilla:
            disparar(*casilla)
        else:
            ui.mostrar_mensaje(f"No entiendo «{t}». Usa por ejemplo B3.")

    # Escucha simulada: 3 s de "voz" y se elige una casilla sin disparar
    HABLADAS = dict(zip("ABCDEFGHIJ", ["a", "be", "ce", "de", "e", "efe", "ge",
                                        "hache", "i", "jota"]))
    NUMEROS = ["uno", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho",
               "nueve", "diez"]

    def escuchar():
        inicio = time.time()

        def nivel():    # ruido de fondo el primer segundo, luego "habla"
            t = time.time() - inicio
            return random.uniform(0.05, 0.15) if t < 1 else random.uniform(0.4, 0.9)

        ui.bloquear(True)
        ui.mostrar_mensaje("🎤 Escuchando… (simulado)")
        ui.empezar_escucha(10, nivel)

        def oido():
            if partida["detenida"]:
                return
            ui.terminar_escucha()
            ui.bloquear(False)
            t = tablero()
            libres = [(f, c) for f in range(t.filas) for c in range(t.columnas)
                      if (f, c) not in t.disparos]
            f, c = random.choice(libres)
            ui.mostrar_oido(f"{HABLADAS[LETRAS[f]]} {NUMEROS[c]}", nombre_casilla(f, c))
            disparar(f, c)
        root.after(3000, oido)

    def parar():
        partida["detenida"] = True
        if tablero().fase == "juego":
            tablero().fase = "fin"
        print("[ROBOT simulado] -> STOP")
        ui.evento_robot("stop", "STOP")
        ui.terminar_escucha()
        ui.bloquear(False)
        ui.escribir_log("=== Partida detenida (STOP) ===")
        ui.actualizar(tablero())
        ui.mostrar_mensaje("Partida detenida. Pulsa «Nueva partida» para empezar otra.")

    def reconectar():
        ui.luz("robot", False, "Modo simulación (prueba de la interfaz, sin robot)")
        ui.evento_robot("esperando")
        ui.mostrar_mensaje("En la prueba de la interfaz no hay robot al que conectarse.")

    def nueva_partida():
        partida["detenida"] = False
        t = tablero()
        configurar(t.filas, t.columnas, t.flota)    # misma configuración
        ui.evento_robot("esperando")

    partida["detenida"] = False
    root = tk.Tk()
    ui = Interfaz(root, {
        "configurar": configurar, "colocar": colocar, "aleatorio": aleatorio,
        "borrar": borrar, "empezar": empezar, "disparar": disparar, "texto": texto,
        "escuchar": escuchar, "nueva_partida": nueva_partida,
        "parar": parar, "reconectar": reconectar,
    })
    ui.luz("robot", False, "Modo simulación (prueba de la interfaz, sin robot)")
    ui.luz("micro", True, "Simulado en la prueba")
    ui.luz("voz", None, "No se usa en la prueba")
    ui.evento_robot("esperando")
    ui.actualizar(tablero())
    root.mainloop()
