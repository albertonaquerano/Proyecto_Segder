# SERVIDOR DE LICENCIAS - Proyecto SEGDER, Partes I, II y III (puerto 6768)
# Canal seguro: RSA (pow) para acordar clave de sesion AES, y AES-CTR para la peticion/respuesta
# Parte II: se verifica la firma digital (RSA con pow) de la peticion de clave

'''
Que hace el servidor de licencias?

Es el banco de llaves del sistema DRM: Guarda las claves AES de todos los contenidos protegidos en el fichero "claves.enc".
Solo entregará la clave de un archivo si quien la pide negocia por un canal seguro y demuestra su identidad por firma digital.

'''
# importamos cositas

import socket as s
import os
import json
import hashlib
import time
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

# Inicalización de las variables

IP = '127.0.0.1' # Escucha por este puerto == localhost
PUERTO = 6768 # puerto 6768
CARPETA_CONTENIDOS = "contenidos"
FICHERO_CLAVES = "claves.enc"
CLAVE_MAESTRA = b'MaestraSGDD2627!' # 16 bytes EXACTOS para cifrar/descifrar "claves.enc" (AES-128)

'''
Funciones ENCR/DECR AES-128 CTR (extraídas de: Ej3_multi_aes_USER.py + MODO_CTR.py)
'''

def cifrado(data, k): # cifrar 
    iv = os.urandom(16) # vector random 16 by
    aesCipher = Cipher(algorithms.AES(k), modes.CTR(iv)) # cifra en AES-CTR
    aesEncryptor = aesCipher.encryptor() # lo encripta
    msg_cifrado = aesEncryptor.update(data) + aesEncryptor.finalize()
    return iv + msg_cifrado # pega el iv delante del criptograma

def descifrado(recibido, k): # descifrar
    iv = recibido[:16] # por la misma lógica, los primeros 16 by son iv
    msg_cifrado = recibido[16:] # los demás es el mensaje
    aesCipher = Cipher(algorithms.AES(k), modes.CTR(iv)) # AES
    aesDecryptor = aesCipher.decryptor() # desencriptar
    data = aesDecryptor.update(msg_cifrado) + aesDecryptor.finalize()  
    return data # datos

'''
Cargar o crear claves.enc cifrado y registrar automaticamente los ficheros de contenidos/
'''

actualizado = False  # Inicializar siempre antes del if

if os.path.exists(FICHERO_CLAVES):
    with open(FICHERO_CLAVES, 'r', encoding='utf-8') as f:
        texto_hex = f.read().strip()
        bytes_cifrados = bytes.fromhex(texto_hex)
        bytes_descifrados = descifrado(bytes_cifrados, CLAVE_MAESTRA)
        texto_json = bytes_descifrados.decode('utf-8')
        CLAVES = json.loads(texto_json)
else:
    CLAVES = {
        "KID_video_promo.mp4": b'1234567890123456'.hex(),
        "KID_imagen_miniatura.jpg": b'abcdefghijklmnop'.hex()
    }
    actualizado = True  # Fuerza a crear claves.enc si no existía

'''
¿Hay algun archivo en la carpeta de contenidos?
'''

if os.path.exists(CARPETA_CONTENIDOS):
    for nombre in os.listdir(CARPETA_CONTENIDOS): # por cada elemento de la lista de contenidos
        ruta = f"contenidos/{nombre}" # guarda ese en una variable y enlaza ruta-archivo
        if os.path.isfile(ruta) and not nombre.lower().startswith("sin_cifrar"): # cuando existe y está cifrado...
            kid = f"KID_{nombre}" # se establecece con formato KID-nombre que buscará el server de contenidos
            if kid not in CLAVES: # si no esta en las claves
                CLAVES[kid] = os.urandom(16).hex() # se genera 16 by aleatorios , se convierten a hexadecimal para el json ( diccionario )
                actualizado = True

if actualizado: # si se ha actualizado
    texto_json = json.dumps(CLAVES) # diccionario -> texto JSON
    bytes_json = texto_json.encode('utf-8') # texto JSON -> bytes
    bytes_cifrados = cifrado(bytes_json, CLAVE_MAESTRA) # cifra con AES-128 CTR (y pega el IV delante)
    texto_hex = bytes_cifrados.hex() # bytes cifrados -> texto hexadecimal
    with open(FICHERO_CLAVES, 'w', encoding='utf-8') as f: # claves.enc en modo escritura, y escribe las claves 
        f.write(texto_hex) # texto hexadecimal en fichero

print(f"Claves registradas: {list(CLAVES.keys())}") # las registradas

'''
Par de claves RSA (generacion con cryptography, operaciones con pow)
'''

clave_privada = rsa.generate_private_key(public_exponent=65537, key_size=2048) # par RSA de 2048 bits
numeros = clave_privada.private_numbers() # crea un objeto cerrado para p,q,n,e,d
n = numeros.public_numbers.n # publico p*q
e = numeros.public_numbers.e # exponente publico
d = numeros.d # exponente privado e*mod 0(n)

'''
Apertura Socket
'''

s_servidor = s.socket(s.AF_INET, s.SOCK_STREAM) # socket con IP y TCP
s_servidor.setsockopt(s.SOL_SOCKET, s.SO_REUSEADDR, 1) # permite reutilizar el puerto nada mas cerrar server
s_servidor.bind((IP, PUERTO)) # tupla ip / puerto
s_servidor.listen()

print(f"Servidor de licencias iniciado en {IP}:{PUERTO}...")

'''
BUCLE PPAL: Cada vez que un cliente se conecta se ejecuta. Es para enlazar User Application para el CDM
'''
try:
    while True:
        cliente, direccion = s_servidor.accept() # aceptar cliente
        try:
            # Saludo y envio de clave publica RSA (n, e)
            cliente.recv(1024)
            cliente.send(json.dumps({"n": n, "e": e}).encode('utf-8')) # envio en json al cliente para que pueda cifrar clave de sesion

            # Recepcion de clave de sesion (RSA con pow) y peticion (AES-CTR)
            mensaje = json.loads(cliente.recv(8192).decode('utf-8'))
            c = int(mensaje["clave_sesion"], 16) # extrae clave de sesion cifrada y transforma en numero entero gigante 
            k_sesion = pow(c, d, n).to_bytes(16, 'big') # descifra con RSA con pow [ c^d mod n ] usando la privada == clave AES aleatoria del CDM, luego 16 by a big endian

            peticion = json.loads(descifrado(bytes.fromhex(mensaje["peticion"]), k_sesion))
            key_id = peticion["key_id"]

            # 3. Verificacion de firma digital (RSA con pow) y marca de tiempo
            n_app = int(peticion["n_app"], 16)
            e_app = peticion["e_app"]
            firma = int(peticion["firma"], 16)
            h = int.from_bytes(hashlib.sha256(f'{key_id}|{peticion["ts"]}'.encode('utf-8')).digest(), 'big')
            firma_valida = (pow(firma, e_app, n_app) == h)
            peticion_reciente = abs(time.time() - peticion["ts"]) < 60

            print(f"Peticion para {key_id} | Firma valida: {firma_valida}")

            # 4. Envio de respuesta cifrada con k_sesion
            if not firma_valida or not peticion_reciente:
                respuesta = {"ok": False, "error": "Firma no valida o peticion caducada"}
            elif key_id in CLAVES:
                respuesta = {"ok": True, "clave": CLAVES[key_id]}
            else:
                respuesta = {"ok": False, "error": "key_id desconocido"}

            cliente.send(cifrado(json.dumps(respuesta).encode('utf-8'), k_sesion).hex().encode('utf-8'))
        except Exception as error:
            print(f"Error con cliente {direccion}: {error}")
        finally:
            cliente.close()
except KeyboardInterrupt:
    print("\nServidor de licencias detenido.")
finally:
    s_servidor.close()