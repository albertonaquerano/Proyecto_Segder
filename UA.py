# UA.py - User Application (Proyecto SEGDER, Parte III)
# Escucha peticiones de la interfaz web en el puerto 6770 y coordina Contenidos (6767), Licencias (6768) y CDM (6769)

import socket as s
import os
import json
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

IP_UA = '127.0.0.1'
PUERTO_UA = 6770

IP_SERVIDOR = '127.0.0.1'
PUERTO_SERVIDOR = 6767
IP_CDM = '127.0.0.1'
PUERTO_CDM = 6769


def cifrado(data, k):
    iv = os.urandom(16)
    aesCipher = Cipher(algorithms.AES(k), modes.CTR(iv))
    aesEncryptor = aesCipher.encryptor()
    msg_cifrado = aesEncryptor.update(data) + aesEncryptor.finalize()
    return iv + msg_cifrado


def descifrado(recibido, k):
    iv = recibido[:16]
    msg_cifrado = recibido[16:]
    aesCipher = Cipher(algorithms.AES(k), modes.CTR(iv))
    aesDecryptor = aesCipher.decryptor()
    data = aesDecryptor.update(msg_cifrado) + aesDecryptor.finalize()
    return data


def enviar_paquete(sock, datos):
    sock.sendall(len(datos).to_bytes(8, 'big') + datos)


def recibir_paquete(sock):
    cabecera = b""
    while len(cabecera) < 8:
        trozo = sock.recv(8 - len(cabecera))
        if not trozo:
            return None
        cabecera += trozo
    tamano = int.from_bytes(cabecera, 'big')
    datos = bytearray()
    while len(datos) < tamano:
        trozo = sock.recv(min(65536, tamano - len(datos)))
        if not trozo:
            break
        datos.extend(trozo)
    return bytes(datos)


def consultar_cdm(datos_dict):
    sock_cdm = s.socket(s.AF_INET, s.SOCK_STREAM)
    sock_cdm.connect((IP_CDM, PUERTO_CDM))

    enviar_paquete(sock_cdm, b"HELLO")
    pub_cdm = json.loads(recibir_paquete(sock_cdm).decode('utf-8'))

    k_ua_cdm = os.urandom(16)
    clave_sesion_rsa = pow(int.from_bytes(k_ua_cdm, 'big'), pub_cdm["e"], pub_cdm["n"])
    datos_cifrados = cifrado(json.dumps(datos_dict).encode('utf-8'), k_ua_cdm)

    enviar_paquete(sock_cdm, json.dumps({
        "clave_sesion": hex(clave_sesion_rsa)[2:],
        "datos": datos_cifrados.hex()
    }).encode('utf-8'))

    respuesta = json.loads(descifrado(bytes.fromhex(recibir_paquete(sock_cdm).decode('utf-8')), k_ua_cdm))
    sock_cdm.close()

    if not respuesta["ok"]:
        raise Exception(respuesta["error"])
    return respuesta


def obtener_contenido_protegido(manifiesto, nombre_archivo, contenido_cifrado):
    ip_lic, puerto_lic = manifiesto["url_licencias"].split(":")
    sock_lic = s.socket(s.AF_INET, s.SOCK_STREAM)
    sock_lic.connect((ip_lic, int(puerto_lic)))

    # 1. Clave pública del Servidor de Licencias
    sock_lic.send(b"HELLO")
    pub_lic = json.loads(sock_lic.recv(4096).decode('utf-8'))

    # 2. Pedir al CDM que prepare y firme la petición de licencia
    resp_cdm_1 = consultar_cdm({
        "accion": "CREAR_SOLICITUD",
        "key_id": manifiesto["key_id"],
        "n_lic": pub_lic["n"],
        "e_lic": pub_lic["e"]
    })

    # 3. Reenviar solicitud al Servidor de Licencias y recoger licencia cifrada
    sock_lic.send(json.dumps(resp_cdm_1["solicitud_servidor"]).encode('utf-8'))
    respuesta_licencia_hex = sock_lic.recv(4096).decode('utf-8')
    sock_lic.close()

    # 4. Enviar licencia y contenido cifrado al CDM para que descifre
    resp_cdm_2 = consultar_cdm({
        "accion": "DESCIFRAR_CONTENIDO",
        "key_id": manifiesto["key_id"],
        "respuesta_licencia": respuesta_licencia_hex,
        "iv": manifiesto["iv"],
        "nombre_archivo": nombre_archivo,
        "contenido_cifrado": contenido_cifrado.hex()
    })
    print(f"Archivo descifrado por el CDM y guardado como: {resp_cdm_2['archivo_guardado']}")
    return resp_cdm_2['archivo_guardado']


def ejecutar_comando(comando):
    cliente = s.socket(s.AF_INET, s.SOCK_STREAM)
    try:
        cliente.connect((IP_SERVIDOR, PUERTO_SERVIDOR))

        if comando.upper().startswith("GET"):
            cliente.send(comando.encode('utf-8'))
            trozos = []
            while True:
                chunk = cliente.recv(65536)
                if not chunk:
                    break
                trozos.append(chunk)
            datos_recibidos = b"".join(trozos)

            separador = b"\n---FIN_MANIFIESTO---\n"
            if separador in datos_recibidos:
                manifiesto_bytes, contenido_fichero = datos_recibidos.split(separador, 1)
                manifiesto = json.loads(manifiesto_bytes.decode('utf-8'))
                nombre = os.path.basename(comando.split()[1])

                print("\n--- Manifiesto ---")
                for k, v in manifiesto.items():
                    print(f"{k}: {v}")

                with open(f"manifiesto_{nombre}.json", 'w', encoding='utf-8') as f:
                    json.dump(manifiesto, f, indent=2)

                if manifiesto["cifrado"]:
                    if manifiesto["modo_cifrado"] != "CTR-cenc":
                        raise Exception(f"Modo no soportado: {manifiesto['modo_cifrado']}")
                    return obtener_contenido_protegido(manifiesto, nombre, contenido_fichero)
                else:
                    nombre_salida = "descargado_" + nombre
                    with open(nombre_salida, 'wb') as f:
                        f.write(contenido_fichero)
                    print(f"Contenido sin cifrar guardado como: {nombre_salida}")
                    return nombre_salida
            else:
                raise Exception(datos_recibidos.decode('utf-8', errors='ignore'))
        else:
            cliente.send(comando.encode('utf-8'))
            salida = cliente.recv(4096).decode('utf-8')
            print(f"\nRespuesta {comando}:\n{salida}")
            return salida
    finally:
        cliente.close()


s_ua = s.socket(s.AF_INET, s.SOCK_STREAM)
s_ua.setsockopt(s.SOL_SOCKET, s.SO_REUSEADDR, 1)
s_ua.bind((IP_UA, PUERTO_UA))
s_ua.listen()

print(f"UA (User Application) escuchando en {IP_UA}:{PUERTO_UA}...")

try:
    while True:
        conn, addr = s_ua.accept()
        try:
            comando = conn.recv(1024).decode('utf-8').strip()
            if not comando:
                continue
            print(f"\n[UA] Orden recibida desde web: {comando}")
            resultado = ejecutar_comando(comando)
            respuesta = {"ok": True, "resultado": resultado}
        except Exception as e:
            print(f"[UA] Error: {e}")
            respuesta = {"ok": False, "error": str(e)}
        finally:
            conn.sendall(json.dumps(respuesta).encode('utf-8'))
            conn.close()
except KeyboardInterrupt:
    print("\nUA detenida.")
finally:
    s_ua.close()