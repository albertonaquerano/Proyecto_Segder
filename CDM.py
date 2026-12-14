# CONTENT DECRYPTION MODULE - Proyecto SEGDER, puerto 6769
# CDM.py: UA y este están conectados exclusivamente para que esta vaya de transportista para permitir aportar
# todo lo necesario para el usuario

'''
Que hace el CDM (Content Decryption Module)?

Es la caja fuerte del cliente DRM. Actua como un modulo aislado en el puerto 6769
al que solo accede la User Application (UA). Su objetivo es que la UA nunca vea ni las claves
de descifrado ni la clave privada de firma:
  1. Genera una solicitud de licencia cifrada para el Servidor de Licencias y la firma con RSA.
  2. Recibe la respuesta cifrada del Servidor de Licencias (a traves de la UA), extrae la clave
     del contenido y descifra el video o imagen guardandolo listo para reproducir.
'''

# librerias
import socket as s
import os
import json
import hashlib
import time
from cryptography.hazmat.primitives.asymmetric import rsa # generacion de claves RSA
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes # cifrado simetrico AES-128 CTR

IP = '127.0.0.1' # que es localhost
PUERTO = 6769 # puerto TCP asignado al CDM

'''
Generacion de dos pares de claves RSA de 2048 bits 
'''
# Par 1: protege el canal seguro entre la UA y el CDM (la UA cifra con e_comm y el CDM descifra con d_comm)
clave_comm = rsa.generate_private_key(public_exponent=65537, key_size=2048)
num_comm = clave_comm.private_numbers()
n_comm, e_comm, d_comm = num_comm.public_numbers.n, num_comm.public_numbers.e, num_comm.d

# Par 2: identidad criptografica para firmar digitalmente las peticiones al Servidor de Licencias (Parte II)
clave_firma = rsa.generate_private_key(public_exponent=65537, key_size=2048)
num_firma = clave_firma.private_numbers()
n_firma, e_firma, d_firma = num_firma.public_numbers.n, num_firma.public_numbers.e, num_firma.d

# Diccionario temporal: guarda la clave de sesion k_cdm_lic de cada key_id mientras la UA va a por la licencia
sesiones_licencia = {}


'''
Funciones de cifrado y descifrado simetrico AES-128 CTR
'''
def cifrado(data, k):
    iv = os.urandom(16) # vector de inicializacion aleatorio de 16 bytes (128 bits)
    aesCipher = Cipher(algorithms.AES(k), modes.CTR(iv))
    aesEncryptor = aesCipher.encryptor()
    msg_cifrado = aesEncryptor.update(data) + aesEncryptor.finalize()
    return iv + msg_cifrado # pega el IV delante del criptograma


def descifrado(recibido, k):
    iv = recibido[:16] # los primeros 16 bytes son el IV
    msg_cifrado = recibido[16:] # el resto son los datos cifrados
    aesCipher = Cipher(algorithms.AES(k), modes.CTR(iv))
    aesDecryptor = aesCipher.decryptor()
    data = aesDecryptor.update(msg_cifrado) + aesDecryptor.finalize()
    return data


'''
Firma digital RSA con pow()
'''
def firmar(mensaje):
    # Calcula el resumen SHA-256 del mensaje y lo convierte a entero grande para operar matematicamente
    h = int.from_bytes(hashlib.sha256(mensaje.encode('utf-8')).digest(), 'big')
    # Firma con la clave privada d_firma: firma = h^d mod n (el servidor verificara con firma^e mod n == h)
    return pow(h, d_firma, n_firma)


'''
Empaquetado TCP con cabecera de 8 bytes (necesario porque recibe videos completos desde la UA)
'''
def enviar_paquete(sock, datos):
    # Antepone el tamano exacto del mensaje en 8 bytes big-endian antes de enviarlo
    sock.sendall(len(datos).to_bytes(8, 'big') + datos)

'''
Funcion en la que se recibe el mensaje, parecido al de bad.js
'''
def recibir_paquete(sock):
    # Se lee primero los 8 bytes de cabecera para saber cuanto ocupa el paquete completo
    cabecera = b""
    while len(cabecera) < 8:
        trozo = sock.recv(8 - len(cabecera))
        if not trozo:
            return None
        cabecera += trozo
    tamano = int.from_bytes(cabecera, 'big')

    # Luego lee en bloques de hasta 64 KB hasta completar todo el archivo o mensaje
    datos = bytearray()
    while len(datos) < tamano:
        trozo = sock.recv(min(65536, tamano - len(datos))) # el numerito por 64KB
        if not trozo:
            break
        datos.extend(trozo)
    return bytes(datos)


'''
Apertura del socket TCP del CDM
'''
s_servidor = s.socket(s.AF_INET, s.SOCK_STREAM)
s_servidor.setsockopt(s.SOL_SOCKET, s.SO_REUSEADDR, 1) # permite reutilizar el puerto al reiniciar
s_servidor.bind((IP, PUERTO))
s_servidor.listen()

print(f"CDM iniciado en {IP}:{PUERTO}...")


'''
BUCLE PRINCIPAL: atiende peticiones cifradas de la UA (CREAR_SOLICITUD y DESCIFRAR_CONTENIDO)
'''
try:
    while True:
        cliente, direccion = s_servidor.accept()
        try:
            # Saludo y envio de clave publica RSA de canal (n_comm, e_comm) a la UA
            if recibir_paquete(cliente) != b"HELLO":
                continue
            enviar_paquete(cliente, json.dumps({"n": n_comm, "e": e_comm}).encode('utf-8'))

            # Descifra la clave de sesion k_ua_cdm con RSA (pow) y abre la peticion con AES-CTR
            paquete = json.loads(recibir_paquete(cliente).decode('utf-8'))
            c_ua = int(paquete["clave_sesion"], 16)
            k_ua_cdm = pow(c_ua, d_comm, n_comm).to_bytes(16, 'big') # m = c^d mod n -> clave AES de 16 bytes
            peticion = json.loads(descifrado(bytes.fromhex(paquete["datos"]), k_ua_cdm))

            accion = peticion["accion"]

            # PRIMIERISSIMA ACCION 1: Preparar y firmar la solicitud de licencia para el Servidor de Licencias 
            if accion == "CREAR_SOLICITUD":
                key_id = peticion["key_id"]
                # Genera una clave AES de sesion exclusiva entre el CDM y el Servidor de Licencias (la UA no la sabe jeje )
                k_cdm_lic = os.urandom(16)
                sesiones_licencia[key_id] = k_cdm_lic

                # Cifra k_cdm_lic con la clave publica del Servidor de Licencias usando pow()
                clave_sesion_lic = pow(int.from_bytes(k_cdm_lic, 'big'), peticion["e_lic"], peticion["n_lic"])
                ts = int(time.time()) # marca de tiempo actual para evitar ataques de repeticion (caduca a los 60s)
                firma_hex = hex(firmar(f"{key_id}|{ts}"))[2:] # firma digital de "KID_archivo|timestamp"

                # Cifra el contenido de la solicitud con k_cdm_lic en modo AES-CTR
                datos_lic = cifrado(json.dumps({
                    "key_id": key_id,
                    "ts": ts,
                    "firma": firma_hex,
                    "n_app": hex(n_firma)[2:], # envia tambien su clave publica de firma para que el servidor verifique
                    "e_app": e_firma
                }).encode('utf-8'), k_cdm_lic)

                # Devuelve a la UA el paquete ya cerrado para que simplemente lo reenvie al Servidor de Licencias
                respuesta = {
                    "ok": True,
                    "solicitud_servidor": {
                        "clave_sesion": hex(clave_sesion_lic)[2:],
                        "peticion": datos_lic.hex()
                    }
                }
                print(f"Solicitud de licencia preparada y firmada para {key_id}")

            # SEGUNDA  ACCION 2: Abrir la licencia cifrada y desencriptar el video o imagen 
            elif accion == "DESCIFRAR_CONTENIDO":
                key_id = peticion["key_id"]
                # Recupera y elimina de memoria la clave de sesion k_cdm_lic asociada a ese contenido
                k_cdm_lic = sesiones_licencia.pop(key_id, None)
                if not k_cdm_lic:
                    raise Exception("Sesion de licencia no encontrada")

                # Descifra la respuesta del Servidor de Licencias y comprueba si autorizo la clave
                resp_lic = json.loads(descifrado(bytes.fromhex(peticion["respuesta_licencia"]), k_cdm_lic))
                if not resp_lic["ok"]:
                    raise Exception(resp_lic["error"])

                # Extrae la clave AES del contenido (k_contenido) y el IV del manifiesto
                k_contenido = bytes.fromhex(resp_lic["clave"])
                iv_contenido = bytes.fromhex(peticion["iv"])
                contenido_cifrado = bytes.fromhex(peticion["contenido_cifrado"])

                # Descifra el archivo multimedia con AES-128 CTR
                aesCipher = Cipher(algorithms.AES(k_contenido), modes.CTR(iv_contenido))
                aesDecryptor = aesCipher.decryptor()
                contenido_claro = aesDecryptor.update(contenido_cifrado) + aesDecryptor.finalize()

                # Guarda el archivo ya descifrado en disco para que el servidor web pueda servirlo al navegador
                nombre_salida = "descargado_" + peticion["nombre_archivo"]
                with open(nombre_salida, 'wb') as f:
                    f.write(contenido_claro)

                print(f"Contenido descifrado y guardado como {nombre_salida}")
                respuesta = {"ok": True, "archivo_guardado": nombre_salida}

            else:
                respuesta = {"ok": False, "error": "Accion desconocida"}

            # Por útlimo, envia la respuesta de vuelta a la UA cifrada con k_ua_cdm
            enviar_paquete(cliente, cifrado(json.dumps(respuesta).encode('utf-8'), k_ua_cdm).hex().encode('utf-8'))
        except Exception as error:
            print(f"Error en CDM: {error}")
        finally:
            cliente.close()
except KeyboardInterrupt:
    print("\nCDM detenido.")
finally:
    s_servidor.close()