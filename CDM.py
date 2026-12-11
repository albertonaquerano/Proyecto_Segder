# CDM (Content Decryption Module) - Proyecto SEGDER, Parte III (puerto 6769)
# Custodia la clave privada de firma, negocia la licencia con el servidor y descifra el contenido

# CDM (Content Decryption Module) - Proyecto SEGDER (Parte III)

import socket as s
import os
import json
import hashlib
import time
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

IP = '127.0.0.1'
PUERTO = 6769

# Clave RSA para el canal seguro UA <-> CDM y clave RSA para firmar peticiones
clave_comm = rsa.generate_private_key(public_exponent=65537, key_size=2048)
num_comm = clave_comm.private_numbers()
n_comm, e_comm, d_comm = num_comm.public_numbers.n, num_comm.public_numbers.e, num_comm.d

clave_firma = rsa.generate_private_key(public_exponent=65537, key_size=2048)
num_firma = clave_firma.private_numbers()
n_firma, e_firma, d_firma = num_firma.public_numbers.n, num_firma.public_numbers.e, num_firma.d

sesiones_licencia = {}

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

def firmar(mensaje):
    h = int.from_bytes(hashlib.sha256(mensaje.encode('utf-8')).digest(), 'big')
    return pow(h, d_firma, n_firma)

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

s_servidor = s.socket(s.AF_INET, s.SOCK_STREAM)
s_servidor.setsockopt(s.SOL_SOCKET, s.SO_REUSEADDR, 1)
s_servidor.bind((IP, PUERTO))
s_servidor.listen()

print(f"CDM iniciado en {IP}:{PUERTO}...")

try:
    while True:
        cliente, direccion = s_servidor.accept()
        try:
            # 1. Intercambio de clave publica RSA con la UA
            if recibir_paquete(cliente) != b"HELLO":
                continue
            enviar_paquete(cliente, json.dumps({"n": n_comm, "e": e_comm}).encode('utf-8'))

            # 2. Descifrado de la peticion recibida desde la UA
            paquete = json.loads(recibir_paquete(cliente).decode('utf-8'))
            c_ua = int(paquete["clave_sesion"], 16)
            k_ua_cdm = pow(c_ua, d_comm, n_comm).to_bytes(16, 'big')
            peticion = json.loads(descifrado(bytes.fromhex(paquete["datos"]), k_ua_cdm))

            accion = peticion["accion"]

            if accion == "CREAR_SOLICITUD":
                key_id = peticion["key_id"]
                k_cdm_lic = os.urandom(16)
                sesiones_licencia[key_id] = k_cdm_lic

                clave_sesion_lic = pow(int.from_bytes(k_cdm_lic, 'big'), peticion["e_lic"], peticion["n_lic"])
                ts = int(time.time())
                firma_hex = hex(firmar(f"{key_id}|{ts}"))[2:]

                datos_lic = cifrado(json.dumps({
                    "key_id": key_id,
                    "ts": ts,
                    "firma": firma_hex,
                    "n_app": hex(n_firma)[2:],
                    "e_app": e_firma
                }).encode('utf-8'), k_cdm_lic)

                respuesta = {
                    "ok": True,
                    "solicitud_servidor": {
                        "clave_sesion": hex(clave_sesion_lic)[2:],
                        "peticion": datos_lic.hex()
                    }
                }
                print(f"Solicitud de licencia preparada y firmada para {key_id}")

            elif accion == "DESCIFRAR_CONTENIDO":
                key_id = peticion["key_id"]
                k_cdm_lic = sesiones_licencia.pop(key_id, None)
                if not k_cdm_lic:
                    raise Exception("Sesion de licencia no encontrada")

                resp_lic = json.loads(descifrado(bytes.fromhex(peticion["respuesta_licencia"]), k_cdm_lic))
                if not resp_lic["ok"]:
                    raise Exception(resp_lic["error"])

                k_contenido = bytes.fromhex(resp_lic["clave"])
                iv_contenido = bytes.fromhex(peticion["iv"])
                contenido_cifrado = bytes.fromhex(peticion["contenido_cifrado"])

                aesCipher = Cipher(algorithms.AES(k_contenido), modes.CTR(iv_contenido))
                aesDecryptor = aesCipher.decryptor()
                contenido_claro = aesDecryptor.update(contenido_cifrado) + aesDecryptor.finalize()

                nombre_salida = "descargado_" + peticion["nombre_archivo"]
                with open(nombre_salida, 'wb') as f:
                    f.write(contenido_claro)

                print(f"Contenido descifrado y guardado como {nombre_salida}")
                respuesta = {"ok": True, "archivo_guardado": nombre_salida}

            else:
                respuesta = {"ok": False, "error": "Accion desconocida"}

            enviar_paquete(cliente, cifrado(json.dumps(respuesta).encode('utf-8'), k_ua_cdm).hex().encode('utf-8'))
        except Exception as error:
            print(f"Error en CDM: {error}")
        finally:
            cliente.close()
except KeyboardInterrupt:
    print("\nCDM detenido.")
finally:
    s_servidor.close()