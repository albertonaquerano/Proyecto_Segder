# servidor_web.py - Servidor HTTPS (puerto 8000) conectado a UA.py (puerto 6770)
'''
¿Que hace el servidor web?

Actua como proxy (puente) entre el navegador y el sistema DRM en python. Este recibe peticiones HTTPS del frontend
( de bad.js ), traduce las acciones del usuario en comandos TCP para la User Application ( IP:puerto => 127.0.0.1:6770),
y protege el acceso a los ficheros del proyecto
'''
# liberias 
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler # levanta server web
import socket as s
import json
import os
from urllib.parse import unquote # para poder coger la marca de agua bien
import ssl # cifra el trafico con https

PORT = 8000 # puerto server https
IP_UA = '127.0.0.1' # que es local host
PUERTO_UA = 6770 # puerto user applicsation

# Solo se sirven estos tipos de fichero: nunca .py, .enc, .key, .json ni la carpeta contenidos/
PERMITIDOS = (".html", ".js", ".css", ".png", ".jpg", ".jpeg", ".bmp", ".gif", ".ico", ".svg",
              ".ttf",".mp4", ".webm", ".ogg")

'''
Funcion para hacer puente con la UA - TCP
'''
def consultar_ua(comando):
    # se prepara el socket, ip puerto, y envío el comando recibido LIST/GET para la UA
    sock = s.socket(s.AF_INET, s.SOCK_STREAM)
    sock.connect((IP_UA, PUERTO_UA))
    sock.sendall(comando.encode('utf-8'))

    trozos = []
    while True: # por siempre
        bloque = sock.recv(4096) # estar escuchando la respuesta
        if not bloque: # hasta que UA cierra conexion
            break
        trozos.append(bloque)
    sock.close()
    return json.loads(b"".join(trozos).decode('utf-8')) # une los fragmentos y convierte el json en un dicc de python

'''
Funcion principal para manejo de url, API interna, cortafuegos...
'''
class ManejadorProyecto(SimpleHTTPRequestHandler):
    '''
    Despiece de la URL
    '''
    def do_GET(self): 
        ruta_, _, peticion = self.path.partition("?") # parte la url en tres trozos usando ? como corte. Guarda lo de antes en ruta entera y los parametros en peticion 
        ruta = ruta_.replace("%20", " ") # convierte los espacios codificados de la ruta en espacios normales
        # si sale listar...
        if ruta == "/listar":
            try:
                resp = consultar_ua("LIST") # pide list a UA para obtener los ficheros disponibles en el server de cont.
                if not resp["ok"]: # si no responde pues hau error 
                    self.responder_json(500, {"ok": False, "error": resp["error"], "videos": [], "imagenes": []})
                    return

                texto = resp["resultado"].strip() # texto de respuesta
                archivos = [] if texto == "No hay ficheros." else [f.strip() for f in texto.splitlines() if f.strip()] # si no hay ficheros se queda vacio, sino, divide la respuesta linea por linea
                # clasifica los nombres en dos listas: videos e imagenes según su extensión
                videos = [f for f in archivos if f.lower().endswith((".mp4", ".webm", ".ogg"))]
                imagenes = [f for f in archivos if f.lower().endswith((".jpg", ".jpeg", ".png", ".bmp"))]

                self.responder_json(200, {"ok": True, "videos": videos, "imagenes": imagenes}) # envia en json
            except Exception as e: # si salta excepcion
                self.responder_json(500, {"ok": False, "error": str(e), "videos": [], "imagenes": []})
            return
        # si sale desbloquear..
        if ruta == "/desbloquear":
            params = {} 
            for par in peticion.split("&"): # Hace una lectura manuak de los parámetros: recorre, divide, y limpia los espacios
                if "=" in par:
                    clave, valor = par.split("=", 1)
                    params[clave] = unquote(valor.replace("+", " ")) # guardando en params

            nombre = os.path.basename(params.get("archivo", "")) # elimina cualquier ruta delante del nombre para evitar accesos indebidos
            # El usuario viaja hasta el Servidor de Contenidos donde limpia los espacios sobrantes recontando el texto a 30 caracteres
            usuario = " ".join(params.get("usuario", "anonimo").split())[:30] or "anonimo" # anonimo si vacio
            if not nombre: # si no se recibe
                self.responder_json(400, {"ok": False, "error": "Falta el parámetro archivo."})
                return
            '''
            Ejecucion del flujo DRM
            '''
            try: 
                resp = consultar_ua(f"GET {nombre} {usuario}") # se recoge el nombre y usuario y se envia a UA
                # es decir: descarga el fichero cifrado, negocia la licencia firmada y lo descifra en el CDM.
                if not resp["ok"]:
                    self.responder_json(500, {"ok": False, "error": resp["error"]})
                    return
                self.responder_json(200, {"ok": True, "url": resp["resultado"]}) # se devuelve la ruta del archivo ya listo al navegador
            except Exception as e:
                self.responder_json(500, {"ok": False, "error": str(e)})
            return

        '''
        Cortafuegos de ficheros estáticos: solo la lista blanca, y nunca la carpeta contenidos/
        '''
       
        if ruta == "/": # si entra a aqui
            self.path = "/proyecto_bad.html" # redigirige a la web
            ruta = self.path
        if ".." in ruta or ruta.lower().startswith("/contenidos") or not ruta.lower().endswith(PERMITIDOS): # devuelve error si la ruta contiene .., a /contenidos o extension fuera de permitidos
            self.responder_json(403, {"ok": False, "error": "Acceso denegado"})
            return
        super().do_GET() # si supera todo,entrega el archivo con normalidad

    ''''
    Responde en JSON: Serializa un dicc json, envia el codigo HTTP correspondiente junto a las cabeceras, y escribe el cuerpo hacia el navegador
    '''
    def responder_json(self, codigo, datos):
        cuerpo = json.dumps(datos).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)


'''
EJECUCIÖN
'''
httpd = ThreadingHTTPServer(("localhost", PORT), ManejadorProyecto) # crea hilo nuevo por petición entrante y cargue todo sin bloqueos

context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER) # carga el certificado autofirmado y la clave privada
context.load_cert_chain('selfsigned.crt', 'private.key')
httpd.socket = context.wrap_socket(httpd.socket, server_side=True) #envuelve el socket del servidor para que toda la comunic. viaje cifrada

print(f"Servidor HTTPS listo en https://localhost:{PORT}/proyecto_bad.html")
try: # que funcione para siempre hasta que haya una onterrupcion con ctrl + O
    httpd.serve_forever()
except KeyboardInterrupt:
    print("\nServidor detenido")