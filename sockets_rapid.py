import socket
import re

# ---------------- CONFIGURACIÓN ----------------

HOST = "127.0.0.1"  # IP del controlador ABB
PORT = 5500

# ------------------------------------------------


def validar_comando(comando):
    """
    Comprueba que el comando tenga uno de los siguientes formatos:

        C3,O       -> Dibujar círculo
        B11,X      -> Dibujar X
        C3,-,C1,C5 -> Dibujar X en C3 y línea de C1 a C5 (barco hundido)
    """

    patron_simbolo = r"^[A-Z]\d{1,2},[XO]$"
    patron_linea = r"^[A-Z]\d{1,2},-,[A-Z]\d{1,2},[A-Z]\d{1,2}$"

    return (
        re.fullmatch(patron_simbolo, comando) is not None
        or re.fullmatch(patron_linea, comando) is not None
    )


def main():

    print("====================================")
    print("     CLIENTE TCP - ROBOT ABB")
    print("====================================")

    print(f"Conectando con {HOST}:{PORT}...")

    try:
        # Crear conexión TCP.
        with socket.create_connection((HOST, PORT), timeout=10) as sock:

            print("Conexión establecida correctamente.")
            print("\nIntroduce los comandos para el robot.")
            print("Ejemplos: C3,O  |  B11,X  |  D3,-,D1,D5")
            print("Escribe 'STOP' para finalizar.\n")

            while True:

                comando = input("Comando > ").strip().upper()

                # Comprobar si se desea cerrar la conexión.
                if comando == "STOP":
                    sock.sendall(b"STOP")
                    print("Solicitud de cierre enviada.")
                    break

                # Validar el formato.
                if not validar_comando(comando):
                    print("Error: formato incorrecto.")
                    print("Utiliza uno de los siguientes formatos:")
                    print("  FILA+COLUMNA,X")
                    print("  FILA+COLUMNA,O")
                    print("  FILA+COLUMNA,-,FILA+COLUMNA,FILA+COLUMNA")
                    print("Ejemplos: C3,O  |  B11,X  |  D3,-,D1,D5\n")
                    continue

                # Enviar comando al controlador.
                sock.sendall(comando.encode("ascii"))

                print(f"Comando enviado: {comando}\n")

    except ConnectionRefusedError:
        print("Error: conexión rechazada.")
        print("Comprueba que el programa RAPID esté ejecutándose.")

    except socket.timeout:
        print("Error: tiempo de espera agotado al conectar.")

    except OSError as error:
        print(f"Error de conexión: {error}")

    print("Cliente TCP finalizado.")


if __name__ == "__main__":
    main()