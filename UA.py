# USER APPLICATION - Proyecto SEGDER, puerto 6770
# UA.py: Interaccion con los diferentes ficheros .py, de las ultimas en ejecutar.


'''
Que hace la User Application (UA)?

Es el director de orquesta del cliente DRM. Recibe ordenes del servidor web (puerto 8000)
por el puerto 6770 y coordina las comunicaciones entre tres piezas sin tocar nunca las claves de descifrado:
  1. Servidor de Contenidos (6767): pide listados (LIST) y descarga manifiestos + archivos cifrados (GET).
  2. CDM - Content Decryption Module (6769): le pide crear peticiones de licencia firmadas y descifrar archivos.
  3. Servidor de Licencias (6768): hace de puente reenviando la solicitud firmada del CDM y devolviendole la licencia.
'''

# librerias
import socket as s
import os
import json
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes # cifrado simetrico AES-128 CTR

IP_UA = '127.0.0.1' # que es localhost (donde escucha la UA)
PUERTO_UA = 6770 # puerto donde el servidor web envia las peticiones a la UA

IP_SERVIDOR = '127.0.0.1'# direccion del Servidor de Contenidos
PUERTO_SERVIDOR = 6767 # puerto del Servidor de Contenidos
IP_CDM = '127.0.0.1' # direccion del modulo de descifrado (CDM)
PUERTO_CDM = 6769 # puerto del CDM


'''
Funciones de cifrado y descifrado simetrico AES-128 CTR (canal seguro UA <-> CDM)
'''
def cifrado(data, k):
    iv = os.urandom(16) # vector de inicializacion aleatorio de 16 bytes (128 bits)
    aesCipher = Cipher(algorithms.AES(k), modes.CTR(iv)) # prepara AES en modo CTR
    aesEncryptor = aesCipher.encryptor()
    msg_cifrado = aesEncryptor.update(data) + aesEncryptor.finalize()
    return iv + msg_cifrado # pega el IV delante del mensaje cifrado para que el CDM pueda abrirlo


def descifrado(recibido, k):
    iv = recibido[:16] # extrae los primeros 16 bytes (el IV)
    msg_cifrado = recibido[16:] # el resto son los datos cifrados
    aesCipher = Cipher(algorithms.AES(k), modes.CTR(iv))
    aesDecryptor = aesCipher.decryptor()
    data = aesDecryptor.update(msg_cifrado) + aesDecryptor.finalize()
    return data # devuelve los bytes descifrados


'''
Funciones de empaquetado TCP con cabecera de tamaño (evita cortes al enviar videos largos al CDM)
[ la pega es que no se puede ir a la parte del video que se prefiera... añadiria complejidad]
'''
def enviar_paquete(sock, datos):
    # Calcula cuanto ocupa "datos" en bytes, lo escribe en una cabecera fija de 8 bytes y lo manda todo junto
    sock.sendall(len(datos).to_bytes(8, 'big') + datos)


def recibir_paquete(sock):
    # Lee primero los 8 bytes de cabecera para saber exactamente cuantos bytes va a recibir
    cabecera = b""
    while len(cabecera) < 8:
        trozo = sock.recv(8 - len(cabecera))
        if not trozo:
            return None
        cabecera += trozo
    tamano = int.from_bytes(cabecera, 'big') # convierte los 8 bytes en un numero entero

    # Sigue leyendo bloques de hasta 64 KB hasta completar el tamañoo exacto del paquete
    datos = bytearray()
    while len(datos) < tamano:
        trozo = sock.recv(min(65536, tamano - len(datos)))
        if not trozo:
            break
        datos.extend(trozo)
    return bytes(datos)


'''
Comunicacion cifrada entre UA y CDM ( clave de sesion acordada con RSA pow + mensajes en AES-CTR)
--> dado que todas las comunicaciones deberán estR CIFRADAS ( o las que se requiera para el modo de proyecto)
'''
def consultar_cdm(datos_dict):
    sock_cdm = s.socket(s.AF_INET, s.SOCK_STREAM) # abre socket
    sock_cdm.connect((IP_CDM, PUERTO_CDM)) # conecta con CDM.py en el puerto 6769

    # Saludo inicial y recepcion de la clave publica RSA (n, e) del CDM
    enviar_paquete(sock_cdm, b"HELLO")
    pub_cdm = json.loads(recibir_paquete(sock_cdm).decode('utf-8'))

    # Genera una clave AES de sesion aleatoria (16 bytes) y la cifra con RSA usando pow()
    k_ua_cdm = os.urandom(16)
    clave_sesion_rsa = pow(int.from_bytes(k_ua_cdm, 'big'), pub_cdm["e"], pub_cdm["n"]) # c = m^e mod n
    datos_cifrados = cifrado(json.dumps(datos_dict).encode('utf-8'), k_ua_cdm) # cifra la orden con AES-CTR

    # Envia la clave de sesion cifrada con RSA + la peticion cifrada con AES
    enviar_paquete(sock_cdm, json.dumps({
        "clave_sesion": hex(clave_sesion_rsa)[2:],
        "datos": datos_cifrados.hex()
    }).encode('utf-8'))

    # Recibe la respuesta cifrada del CDM, la descifra con k_ua_cdm y cierra el socket
    respuesta = json.loads(descifrado(bytes.fromhex(recibir_paquete(sock_cdm).decode('utf-8')), k_ua_cdm))
    sock_cdm.close()

    if not respuesta["ok"]:
        raise Exception(respuesta["error"])
    return respuesta


'''
Flujo completo de obtencion de licencia y descifrado de contenido protegido IMPORTANTE
Dividido en pasos para mayor comprensión jeje
'''
def obtener_contenido_protegido(manifiesto, nombre_archivo, contenido_cifrado):
    # Saca la IP y puerto del Servidor de Licencias desde el manifiesto (127.0.0.1:6768)
    ip_lic, puerto_lic = manifiesto["url_licencias"].split(":")
    sock_lic = s.socket(s.AF_INET, s.SOCK_STREAM)
    sock_lic.connect((ip_lic, int(puerto_lic)))

    # Paso 1: Pide la clave publica RSA del Servidor de Licencias para pasarsela al CDM
    sock_lic.send(b"HELLO")
    pub_lic = json.loads(sock_lic.recv(4096).decode('utf-8'))

    # Paso 2: Pide al CDM que prepare la peticion de licencia, la firme con su clave privada del RSA y la cifre para el servidor
    resp_cdm_1 = consultar_cdm({
        "accion": "CREAR_SOLICITUD",
        "key_id": manifiesto["key_id"],
        "n_lic": pub_lic["n"],
        "e_lic": pub_lic["e"]
    })

    # Paso 3: La UA hace de puente: reenvia la solicitud al Servidor de Licencias y recoge la respuesta cifrada
    sock_lic.send(json.dumps(resp_cdm_1["solicitud_servidor"]).encode('utf-8'))
    respuesta_licencia_hex = sock_lic.recv(4096).decode('utf-8')
    sock_lic.close()

    # Paso 4: Entrega al CDM la licencia cifrada junto con el video/imagen cifrado para que lo descifre y lo guarde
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


'''
Ejecucion de comandos contra el Servidor de Contenidos (LIST y GET)
'''
def ejecutar_comando(comando):
    cliente = s.socket(s.AF_INET, s.SOCK_STREAM)
    try:
        cliente.connect((IP_SERVIDOR, PUERTO_SERVIDOR)) # conecta con Servidor_Contenidos.py (6767)

        # Si el comando empieza por GET...
        if comando.upper().startswith("GET"):
            cliente.send(comando.encode('utf-8'))
            trozos = []
            while True: # lee toda la respuesta (manifiesto + fichero) hasta que el servidor cierre conexion
                chunk = cliente.recv(65536)
                if not chunk:
                    break
                trozos.append(chunk)
            datos_recibidos = b"".join(trozos)

            # Separa el manifiesto JSON de los bytes del archivo usando la marca fija
            separador = b"\n---FIN_MANIFIESTO---\n"
            if separador in datos_recibidos:
                manifiesto_bytes, contenido_fichero = datos_recibidos.split(separador, 1)
                manifiesto = json.loads(manifiesto_bytes.decode('utf-8'))
                nombre = os.path.basename(comando.split()[1])

                # Muestra por consola y guarda en disco el manifiesto recibido
                print("\n--- Manifiesto ---")
                for k, v in manifiesto.items():
                    print(f"{k}: {v}")

                with open(f"manifiesto_{nombre}.json", 'w', encoding='utf-8') as f:
                    json.dump(manifiesto, f, indent=2)

                # Comprueba si el contenido viene cifrado o en claro 
                if manifiesto["cifrado"]:
                    if manifiesto["modo_cifrado"] != "CTR":
                        raise Exception(f"Modo no soportado: {manifiesto['modo_cifrado']}")
                    # Si esta cifrado, inicia el protocolo de licencia + CDM
                    return obtener_contenido_protegido(manifiesto, nombre, contenido_fichero)
                else:
                    # Si NO esta cifrado (ej. prefijo "sin_cifrar"), lo guarda directamente sin pedir licencia
                    nombre_salida = "descargado_" + nombre
                    with open(nombre_salida, 'wb') as f:
                        f.write(contenido_fichero)
                    print(f"Contenido sin cifrar guardado como: {nombre_salida}")
                    return nombre_salida
            else:
                raise Exception(datos_recibidos.decode('utf-8', errors='ignore'))

        # Si es otro comando (como LIST o LIST mp4)...
        else:
            cliente.send(comando.encode('utf-8'))
            salida = cliente.recv(4096).decode('utf-8')
            print(f"\nRespuesta {comando}:\n{salida}")
            return salida
    finally:
        cliente.close() # cierra el socket con el Servidor de Contenidos


'''
EJECUCION PRINCIPAL: Servidor TCP de la UA escuchando al servidor web (puerto 6770)
'''
s_ua = s.socket(s.AF_INET, s.SOCK_STREAM)
s_ua.setsockopt(s.SOL_SOCKET, s.SO_REUSEADDR, 1) # permite reutilizar el puerto inmediatamente al reiniciar
s_ua.bind((IP_UA, PUERTO_UA))
s_ua.listen()

print(f"UA (User Application) escuchando en {IP_UA}:{PUERTO_UA}...")

try:
    while True: # por siempre hasta Ctrl + C
        conn, addr = s_ua.accept() # acepta conexion entrante de servidor_web.py
        try:
            comando = conn.recv(1024).decode('utf-8').strip() # lee el comando ("LIST" o "GET archivo usuario")
            if not comando:
                continue
            print(f"\n[UA] Orden recibida desde web: {comando}")
            resultado = ejecutar_comando(comando)
            respuesta = {"ok": True, "resultado": resultado}
        except Exception as e:
            print(f"[UA] Error: {e}")
            respuesta = {"ok": False, "error": str(e)}
        finally:
            conn.sendall(json.dumps(respuesta).encode('utf-8')) # devuelve el resultado en JSON al servidor web
            conn.close()
except KeyboardInterrupt:
    print("\nUA detenida.")
finally:
    s_ua.close() # libera el puerto 6770 al salir