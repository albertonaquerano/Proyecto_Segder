# SERVIDOR DE CONTENIDOS - Proyecto SEGDER, Partes I y II (puerto 6767)
# Parte II: las imagenes llevan una marca de agua visible con el nombre del usuario

import socket as s
import os
import sys
import io
import json
from PIL import Image, ImageDraw, ImageFont
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

IP = '127.0.0.1'
PUERTO = 6767
CARPETA = "contenidos"
FICHERO_CLAVES = "claves.enc"
FUENTE_PATH = "dtmf_fuente.ttf"
CLAVE_MAESTRA = b'MaestraSGDD2627!'
FORMATOS_IMAGEN = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".bmp": "BMP"}

def descifrado(recibido, k):
    iv = recibido[:16]
    msg_cifrado = recibido[16:]
    aesCipher = Cipher(algorithms.AES(k), modes.CTR(iv))
    aesDecryptor = aesCipher.decryptor()
    data = aesDecryptor.update(msg_cifrado) + aesDecryptor.finalize()
    return data

# Carga de fuente y marca de agua visible (estilo P3: ejercicio1.py)
def cargar_fuente(tamano):
    try:
        return ImageFont.truetype(FUENTE_PATH, tamano)
    except OSError:
        return ImageFont.load_default(size=tamano)

def aplicar_marca_agua(contenido, texto, formato):
    img = Image.open(io.BytesIO(contenido)).convert("RGBA")
    capa = Image.new("RGBA", img.size, (255, 255, 255, 0))
    dibujo = ImageDraw.Draw(capa)

    fuente = cargar_fuente(max(15, img.width // 19))
    dibujo.text((20, 20), texto, fill=(255, 255, 255, 128), font=fuente)

    resultado = Image.alpha_composite(img, capa).convert("RGB")
    salida = io.BytesIO()
    if formato == "JPEG":
        resultado.save(salida, format=formato, quality=95)
    else:
        resultado.save(salida, format=formato)
    return salida.getvalue()

if not os.path.exists(FICHERO_CLAVES):
    print("Error: no existe claves.enc. Arranca primero Servidor_licencias.py")
    sys.exit()

os.makedirs(CARPETA, exist_ok=True)

s_servidor = s.socket(s.AF_INET, s.SOCK_STREAM)
s_servidor.setsockopt(s.SOL_SOCKET, s.SO_REUSEADDR, 1)
s_servidor.bind((IP, PUERTO))
s_servidor.listen()

print(f"Servidor de contenidos iniciado en {IP}:{PUERTO}...")

try:
    while True:
        cliente, direccion = s_servidor.accept()
        try:
            peticion = cliente.recv(1024).decode('utf-8').strip()
            partes = peticion.split()
            if not partes:
                continue

            comando = partes[0].upper()

            if comando == "LIST":
                archivos = os.listdir(CARPETA)
                if len(partes) > 1:
                    extension = partes[1].lower().lstrip('.')
                    archivos = [f for f in archivos if f.lower().endswith(f".{extension}")]
                respuesta = "\n".join(archivos) if archivos else "No hay ficheros."
                cliente.send(respuesta.encode('utf-8'))

            elif comando == "GET" and len(partes) > 1:
                nombre_archivo = os.path.basename(partes[1])
                usuario = " ".join(partes[2:]) if len(partes) > 2 else "anonimo"
                ruta_archivo = f"contenidos/{nombre_archivo}"

                if os.path.isfile(ruta_archivo):
                    with open(ruta_archivo, 'rb') as f:
                        contenido = f.read()

                    # Marca de agua visible si es imagen (Parte II)
                    extension = os.path.splitext(nombre_archivo)[1].lower()
                    if extension in FORMATOS_IMAGEN:
                        contenido = aplicar_marca_agua(contenido, usuario, FORMATOS_IMAGEN[extension])
                        print(f"Marca de agua '{usuario}' aplicada a {nombre_archivo}")

                    with open(FICHERO_CLAVES, 'r', encoding='utf-8') as f:
                        claves = json.loads(descifrado(bytes.fromhex(f.read().strip()), CLAVE_MAESTRA))

                    key_id = f"KID_{nombre_archivo}"
                    if key_id in claves:
                        # Cifrado AES-128 CTR (estilo P2: MODO_CTR.py)
                        iv = os.urandom(16)
                        k = bytes.fromhex(claves[key_id])
                        aesCipher = Cipher(algorithms.AES(k), modes.CTR(iv))
                        aesEncryptor = aesCipher.encryptor()
                        contenido = aesEncryptor.update(contenido) + aesEncryptor.finalize()
                        manifiesto = {
                            "cifrado": True,
                            "modo_cifrado": "CTR-cenc",
                            "url_licencias": "127.0.0.1:6768",
                            "key_id": key_id,
                            "iv": iv.hex()
                        }
                    else:
                        manifiesto = {
                            "cifrado": False,
                            "modo_cifrado": "NONE",
                            "url_licencias": "127.0.0.1:6768",
                            "key_id": "NONE",
                            "iv": "NONE"
                        }

                    cliente.send(json.dumps(manifiesto).encode('utf-8') + b"\n---FIN_MANIFIESTO---\n")
                    cliente.sendall(contenido)
                    print(f"Enviado '{nombre_archivo}' (cifrado={manifiesto['cifrado']})")
                else:
                    cliente.send("Error: Archivo no encontrado".encode('utf-8'))
        except Exception as error:
            print(f"Error con cliente {direccion}: {error}")
        finally:
            cliente.close()
except KeyboardInterrupt:
    print("\nServidor de contenidos detenido.")
finally:
    s_servidor.close()