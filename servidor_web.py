# servidor_web.py - Servidor HTTP (puerto 8000) conectado a UA.py (puerto 6770)
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, unquote
import posixpath
import socket as s
import json
import os

PORT = 8000
IP_UA = '127.0.0.1'
PUERTO_UA = 6770

# Solo se sirven estos tipos de fichero: nunca .py, .enc, .key, .json ni la carpeta contenidos/
PERMITIDOS = (".html", ".js", ".css", ".png", ".jpg", ".jpeg", ".bmp", ".gif", ".ico", ".svg",
              ".ttf", ".woff", ".woff2", ".mp4", ".webm", ".ogg")


def consultar_ua(comando):
    sock = s.socket(s.AF_INET, s.SOCK_STREAM)
    sock.connect((IP_UA, PUERTO_UA))
    sock.sendall(comando.encode('utf-8'))

    trozos = []
    while True:
        chunk = sock.recv(4096)
        if not chunk:
            break
        trozos.append(chunk)
    sock.close()
    return json.loads(b"".join(trozos).decode('utf-8'))


class ManejadorProyecto(SimpleHTTPRequestHandler):

    def do_GET(self):
        ruta_url = urlparse(self.path)
        ruta = posixpath.normpath(unquote(ruta_url.path))

        if ruta == "/listar":
            try:
                resp = consultar_ua("LIST")
                if not resp["ok"]:
                    self.responder_json(500, {"ok": False, "error": resp["error"], "videos": [], "imagenes": []})
                    return

                texto = resp["resultado"].strip()
                archivos = [] if texto == "No hay ficheros." else [f.strip() for f in texto.splitlines() if f.strip()]
                videos = [f for f in archivos if f.lower().endswith((".mp4", ".webm", ".ogg"))]
                imagenes = [f for f in archivos if f.lower().endswith((".jpg", ".jpeg", ".png", ".bmp"))]

                self.responder_json(200, {"ok": True, "videos": videos, "imagenes": imagenes})
            except Exception as e:
                self.responder_json(500, {"ok": False, "error": str(e), "videos": [], "imagenes": []})
            return

        if ruta == "/desbloquear":
            params = parse_qs(ruta_url.query)
            nombre = os.path.basename(params.get("archivo", [""])[0])
            # El usuario viaja hasta el Servidor de Contenidos: es el texto de la marca de agua (Parte II)
            usuario = " ".join(params.get("usuario", ["anonimo"])[0].split())[:30] or "anonimo"
            if not nombre:
                self.responder_json(400, {"ok": False, "error": "Falta el parámetro archivo."})
                return

            try:
                resp = consultar_ua(f"GET {nombre} {usuario}")
                if not resp["ok"]:
                    self.responder_json(500, {"ok": False, "error": resp["error"]})
                    return
                self.responder_json(200, {"ok": True, "url": resp["resultado"]})
            except Exception as e:
                self.responder_json(500, {"ok": False, "error": str(e)})
            return

        # Ficheros estáticos: solo la lista blanca, y nunca la carpeta contenidos/
        if ruta == "/":
            self.path = "/proyecto_bad.html"
            ruta = self.path
        if ruta.lower().startswith("/contenidos") or not ruta.lower().endswith(PERMITIDOS):
            self.responder_json(403, {"ok": False, "error": "Acceso denegado"})
            return
        super().do_GET()

    def responder_json(self, codigo, datos):
        cuerpo = json.dumps(datos).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)


httpd = ThreadingHTTPServer(("localhost", PORT), ManejadorProyecto)
print(f"Servidor web listo en http://localhost:{PORT}/proyecto_bad.html")
try:
    httpd.serve_forever()
except KeyboardInterrupt:
    print("\nServidor detenido")
    httpd.server_close()