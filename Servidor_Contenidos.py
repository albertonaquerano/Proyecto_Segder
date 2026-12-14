# SERVIDOR DE CONTENIDOS - Proyecto SEGDER, (puerto 6767)

# Servidor_Contenidos.py : conectado a UA.py
'''
¿Que hace el servidor de contenidos?

Es el almacen multimedia del sistema DRM: guarda los videos e imagenes originales en la carpeta contenidos/.
Atiende comandos TCP de la User Application (LIST y GET). Si le piden una imagen, le estampa una marca de agua
visible con el nombre del usuario, consulta claves.enc para cifrar el fichero con AES-128 CTR
y lo envia junto con su manifiesto JSON.
'''
# librerias
import socket as s
import unicodedata
import os
import sys
import io
import json
from PIL import Image, ImageDraw, ImageFont # para editar imagenes y poner texto encima
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes # cifrado simetrico AES

IP = '127.0.0.1' # que es localhost
PUERTO = 6767 # puerto servidor de contenidos
CARPETA = "contenidos" # carpeta donde estan los videos e imagenes originales
FICHERO_CLAVES = "claves.enc" # fichero cifrado con las claves de cada archivo
FUENTE_PATH = "dtmf_fuente.ttf" # tipografia de Bad Bunny para la marca de agua
CLAVE_MAESTRA = b'MaestraSGDD2627!' # clave de 16 bytes exactos (AES-128) para abrir claves.enc
FORMATOS_IMAGEN = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".bmp": "BMP"} # formatos que llevan marca de agua

'''
Funcion para descifrar claves.enc (AES-128 CTR)
'''
def descifrado(recibido, k):
    iv = recibido[:16] # los primeros 16 bytes son el vector de inicializacion (IV)
    msg_cifrado = recibido[16:] # el resto son los datos cifrados
    aesCipher = Cipher(algorithms.AES(k), modes.CTR(iv)) # prepara AES en modo CTR
    aesDecryptor = aesCipher.decryptor()
    data = aesDecryptor.update(msg_cifrado) + aesDecryptor.finalize()
    return data # devuelve los bytes descifrados

'''
Funciones para cargar fuente y estampar marca de agua visible 
'''
def cargar_fuente(tamano):
    try:
        return ImageFont.truetype(FUENTE_PATH, tamano) # intenta cargar la fuente personalizada
    except OSError:
        return ImageFont.load_default(size=tamano) # si no esta el .ttf, usa la fuente por defecto

def aplicar_marca_agua(contenido, texto, formato):
    texto = unicodedata.normalize('NFD', texto).encode('ascii', 'ignore').decode('utf-8')
    texto = " ".join(texto.replace(",", " ").split()) or "anonimo"

    img = Image.open(io.BytesIO(contenido)).convert("RGBA") # abre los bytes de la imagen con canal alfa (transparencia)
    capa = Image.new("RGBA", img.size, (255, 255, 255, 0)) # crea una capa transparente del mismo tamano
    dibujo = ImageDraw.Draw(capa)

    # Ajusta el tamano de letra para que quepa centrado sin salirse por los lados
    tamano = max(16, img.width // 18)
    fuente = cargar_fuente(tamano)
    bbox = dibujo.textbbox((0, 0), texto, font=fuente)
    ancho_texto = bbox[2] - bbox[0]
    while ancho_texto > int(img.width * 0.75) and tamano > 12:
        tamano -= 2
        fuente = cargar_fuente(tamano)
        bbox = dibujo.textbbox((0, 0), texto, font=fuente)
        ancho_texto = bbox[2] - bbox[0]

    alto_texto = bbox[3] - bbox[1]
    x = (img.width - ancho_texto) // 2
    y = (img.height - alto_texto) // 2

    # Sombra oscura + texto blanco semitransparente en el centro exacto
    dibujo.text((x + 2, y + 2), texto, fill=(0, 0, 0, 140), font=fuente)
    dibujo.text((x, y), texto, fill=(255, 255, 255, 175), font=fuente)

    resultado = Image.alpha_composite(img, capa).convert("RGB") # fusiona foto + texto y vuelve a RGB
    salida = io.BytesIO() # buffer en memoria para guardar la imagen resultante
    if formato == "JPEG":
        resultado.save(salida, format=formato, quality=95) # guardar 
    else:
        resultado.save(salida, format=formato)
    return salida.getvalue() # devuelve los bytes de la imagen ya marcada

'''
Comprobaciones iniciales y apertura del socket TCP
'''
if not os.path.exists(FICHERO_CLAVES): # si no existe claves.enc no puede saber que archivos cifrar
    print("Error: no existe claves.enc. Arranca primero Servidor_licencias.py")
    sys.exit()

os.makedirs(CARPETA, exist_ok=True) # crea la carpeta contenidos/ si no existia

s_servidor = s.socket(s.AF_INET, s.SOCK_STREAM) # crea socket TCP
s_servidor.setsockopt(s.SOL_SOCKET, s.SO_REUSEADDR, 1) # permite reutilizar el puerto al reiniciar
s_servidor.bind((IP, PUERTO)) # enlaza ip y puerto 6767
s_servidor.listen()

print(f"Servidor de contenidos iniciado en {IP}:{PUERTO}...")

'''
BUCLE PRINCIPAL: atiende comandos LIST y GET de la UA
'''
try:
    while True: # por siempre
        cliente, direccion = s_servidor.accept() # espera conexion de la UA
        try:
            peticion = cliente.recv(1024).decode('utf-8').strip() # lee el comando recibido
            partes = peticion.split() # trocea por espacios: comocr ["GET", "foto.jpg", "David"]
            if not partes:
                continue

            comando = partes[0].upper()

            # si pide LIST...
            if comando == "LIST":
                archivos = os.listdir(CARPETA) # saca todos los ficheros de contenidos/
                if len(partes) > 1: # si viene acompanado de extension (ej. "LIST mp4"), se filtra ejje
                    extension = partes[1].lower().lstrip('.') # pasa la extensión a minúsculas y le quita el punto inicial ( para que funcionen igual LIST mp4 == LIST .mp4)
                    archivos = [f for f in archivos if f.lower().endswith(f".{extension}")] # recorre la lista y conserva unicamente los archivos que acaban en esa extension
                respuesta = "\n".join(archivos) if archivos else "No hay ficheros." # junta todos los arhivos separados en una linea, sino, pone que no hay ficheros
                cliente.send(respuesta.encode('utf-8')) # devuelve el listado a la UA

            # si pide GET...
            elif comando == "GET" and len(partes) > 1:
                nombre_archivo = os.path.basename(partes[1]) # limpia el nombre para evitar rutas maliciosas
                usuario = " ".join(partes[2:]) if len(partes) > 2 else "anonimo" # recoge el nombre de usuario o pone anonimo
                ruta_archivo = f"contenidos/{nombre_archivo}" # donde coger el archivo

                if os.path.isfile(ruta_archivo):
                    with open(ruta_archivo, 'rb') as f: # lee el fichero original en bytes
                        contenido = f.read()

                    # si es una imagen, aplica la marca de agua visible antes de cifrar
                    extension = os.path.splitext(nombre_archivo)[1].lower()
                    if extension in FORMATOS_IMAGEN: # si la extensión está en los formatos indicados
                        contenido = aplicar_marca_agua(contenido, usuario, FORMATOS_IMAGEN[extension]) # se aplica la marca de agua a un contenido, del nombre de usuario, con la extensión x
                        print(f"Marca de agua '{usuario}' aplicada a {nombre_archivo}")

                    # lee y descifra claves.enc con la clave maestra para ver si el fichero tiene clave
                    with open(FICHERO_CLAVES, 'r', encoding='utf-8') as f:
                        claves = json.loads(descifrado(bytes.fromhex(f.read().strip()), CLAVE_MAESTRA))

                    key_id = f"KID_{nombre_archivo}"
                    if key_id in claves: # si tiene clave registrada
                        # cifra el contenido con AES-128 CTR
                        iv = os.urandom(16) # vector de inicializacion aleatorio de 16 bytes
                        k = bytes.fromhex(claves[key_id]) # clave AES del contenido
                        aesCipher = Cipher(algorithms.AES(k), modes.CTR(iv)) #cifrar con CTR
                        aesEncryptor = aesCipher.encryptor()
                        contenido = aesEncryptor.update(contenido) + aesEncryptor.finalize()
                        # prepara el manifiesto indicando que esta cifrado y donde pedir la licencia
                        manifiesto = {
                            "cifrado": True,
                            "modo_cifrado": "CTR",
                            "url_licencias": "127.0.0.1:6768",
                            "key_id": key_id,
                            "iv": iv.hex()
                        }
                    else:
                        # si no esta en claves.enc ( sin cifrar por ejempko ), lo manda tal cual
                        manifiesto = {
                            "cifrado": False,
                            "modo_cifrado": "NONE",
                            "url_licencias": "127.0.0.1:6768",
                            "key_id": "NONE",
                            "iv": "NONE"
                        }

                    # envia primero el manifiesto, luego el separador y por ultimo los bytes del archivo
                    cliente.send(json.dumps(manifiesto).encode('utf-8') + b"\n---FIN_MANIFIESTO---\n")
                    cliente.sendall(contenido)
                    print(f"Enviado '{nombre_archivo}' (cifrado={manifiesto['cifrado']})")
                else:
                    cliente.send("Error: Archivo no encontrado".encode('utf-8'))
        except Exception as error:
            print(f"Error con cliente {direccion}: {error}")
        finally:
            cliente.close() # cierra la conexion con este cliente
except KeyboardInterrupt: # hasta que haya una interrupcion con ctrl + C
    print("\nServidor de contenidos detenido.")
finally:
    s_servidor.close() # libera el puerto al cerrar el servidor