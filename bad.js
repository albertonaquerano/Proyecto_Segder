// Archivo JS - Bad Bunny: carrusel de vídeos (Servidor de Contenidos) y firma de imágenes con marco
// Usa los endpoints del servidor web: /listar y /desbloquear (vídeos e imágenes pasan por el sistema DRM)

const video = document.getElementById('video');
const infoVideo = document.getElementById('infoVideo');
const canvas = document.getElementById('lienzo');
const ctx = canvas.getContext('2d');
const estado = document.getElementById('estado');

// n = 1 bit menos significativo por canal RGB (máxima calidad visual)
const N_LSB = 1;
const FIN = "######";
const encoder = new TextEncoder();
const decoder = new TextDecoder();

let videos = [];
let indiceVideo = 0;
let peticion = 0; // para ignorar respuestas antiguas si se cambia rápido de vídeo
let imagenOriginal = null;
let nombreImagenActual = "";
let marcoListo = false;

const marco = new Image();
marco.onload = () => { marcoListo = true; };
marco.src = `marco.png?t=${Date.now()}`;

function ponerEstado(html) {
    estado.innerHTML = html;
}

// Pide el fichero al sistema DRM (UA -> Servidor de Contenidos -> licencia -> CDM) y devuelve su URL.
// Se envía el nombre del usuario: el Servidor de Contenidos lo escribe como marca de agua en las imágenes.
async function rutaDesbloqueada(nombre) {
    const usuario = document.getElementById('nombreFirma').value.trim() || 'anonimo';
    const datos = await (await fetch(`/desbloquear?archivo=${encodeURIComponent(nombre)}&usuario=${encodeURIComponent(usuario)}`)).json();
    if (!datos.ok) throw new Error(datos.error);
    return `${datos.url}?t=${Date.now()}`;
}

async function cargarContenidos() {
    try {
        const datos = await (await fetch('/listar')).json();

        videos = datos.videos;
        if (videos.length === 0) {
            infoVideo.textContent = 'No hay vídeos disponibles en el servidor de contenidos.';
        } else {
            mostrarVideo(0, false);
        }

        const contenedor = document.getElementById('miniaturas');
        contenedor.innerHTML = '';
        if (datos.imagenes.length === 0) {
            contenedor.textContent = 'No hay imágenes en el servidor de contenidos.';
            ponerEstado('<b>Estado:</b> Sin imágenes para firmar.');
        } else {
            datos.imagenes.forEach((nombre) => {
                const btn = document.createElement('button');
                btn.className = 'miniatura';
                btn.title = nombre;
                const mini = document.createElement('img');
                mini.alt = nombre;
                rutaDesbloqueada(nombre).then((url) => { mini.src = url; }).catch(() => {});
                btn.appendChild(mini);
                btn.onclick = () => cargarImagenContenidos(nombre, btn);
                contenedor.appendChild(btn);
            });
            contenedor.firstElementChild.click();
        }
    } catch (err) {
        infoVideo.textContent = `Error: no se pudieron listar los contenidos (${err.message}).`;
        ponerEstado(`<b>Error:</b> No se pudieron listar los contenidos (${err.message}).`);
    }
}

// CARRUSEL: el servidor valida la clave (claves.enc) y devuelve la URL del vídeo descifrado
async function mostrarVideo(i, reproducir) {
    if (videos.length === 0) return;
    indiceVideo = (i + videos.length) % videos.length; // circular: tras el último vuelve al primero
    const nombre = videos[indiceVideo];
    const mio = ++peticion;

    // 1. Pone "(Cargando...)" al lado del título nada más pulsar la flecha
    infoVideo.textContent = `${indiceVideo + 1} / ${videos.length} · ${nombre} (Cargando...)`;

    try {
        const url = await rutaDesbloqueada(nombre);
        if (mio !== peticion) return;

        // 2. En cuanto termina de descifrar, quita el aviso y deja solo el título
        infoVideo.textContent = `${indiceVideo + 1} / ${videos.length} · ${nombre}`;
        video.src = url;
        if (reproducir) video.play().catch(() => {});
    } catch (err) {
        infoVideo.textContent = `Error: ${err.message}`;
    }
}

document.getElementById('anterior').onclick = () => mostrarVideo(indiceVideo - 1, true);
document.getElementById('siguiente').onclick = () => mostrarVideo(indiceVideo + 1, true);

// FIRMA DE IMÁGENES: la imagen llega del sistema DRM, ya con la marca de agua del usuario
function cargarImagenContenidos(nombre, boton) {
    const img = new Image();
    img.onload = () => {
        imagenOriginal = img;
        nombreImagenActual = nombre;
        canvas.width = img.width;
        canvas.height = img.height;
        ctx.drawImage(img, 0, 0);
        document.querySelectorAll('.miniatura').forEach(m => m.classList.remove('activa'));
        boton.classList.add('activa');
        ponerEstado(`<b>Estado:</b> Imagen ${nombre} recibida del servidor de contenidos (${img.width}x${img.height} px).`);
    };
    img.onerror = () => {
        ponerEstado(`<b>Error:</b> No se pudo cargar ${nombre}.`);
    };
    ponerEstado(`<b>Estado:</b> Solicitando ${nombre} al sistema DRM...`);
    rutaDesbloqueada(nombre)
        .then((url) => { img.src = url; })
        .catch((err) => ponerEstado(`<b>Error:</b> ${err.message}`));
}

document.getElementById('subirImagen').onchange = function (e) {
    const archivo = e.target.files[0];
    if (!archivo) return;

    const urlTemporal = URL.createObjectURL(archivo);
    const img = new Image();

    img.onload = () => {
        imagenOriginal = img;
        nombreImagenActual = archivo.name;
        canvas.width = img.width;
        canvas.height = img.height;
        ctx.drawImage(img, 0, 0);

        document.querySelectorAll('.miniatura').forEach(m => m.classList.remove('activa'));
        ponerEstado(`<b>Estado:</b> Imagen local "${archivo.name}" cargada (${img.width}x${img.height} px).`);
        URL.revokeObjectURL(urlTemporal);
    };

    img.onerror = () => {
        ponerEstado(`<b>Error:</b> No se pudo abrir la imagen seleccionada.`);
        URL.revokeObjectURL(urlTemporal);
    };

    img.src = urlTemporal;
};

function firmarImagen() {
    if (!imagenOriginal) return alert("No hay ninguna imagen cargada.");
    const nombre = document.getElementById('nombreFirma').value.trim();
    if (!nombre) return alert("Introduce un nombre para la firma.");

    // 1. Redibujar la imagen original limpia
    canvas.width = imagenOriginal.width;
    canvas.height = imagenOriginal.height;
    ctx.drawImage(imagenOriginal, 0, 0);

    // 2. Superponer marco.png
    if (marcoListo) {
        ctx.drawImage(marco, 0, 0, canvas.width, canvas.height);
    }

    // 3. Dibujar texto visible con el nombre dentro del hueco de la foto
    const tamFuente = Math.max(14, Math.round(canvas.width / 34));
    ctx.font = `bold ${tamFuente}px sans-serif`;
    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    const x = Math.round(canvas.width * 0.16);
    const y = Math.round(canvas.height * 0.20);
    ctx.fillStyle = "rgba(0, 0, 0, 0.65)";
    ctx.fillText(nombre, x + 2, y + 2);
    ctx.fillStyle = "rgba(255, 255, 255, 0.92)";
    ctx.fillText(nombre, x, y);

    // 4. Ocultar firma invisible LSB (n = 1) después de dibujar marco y texto
    const bytes = encoder.encode(nombre + FIN);
    let bits = "";
    for (const b of bytes) {
        bits += b.toString(2).padStart(8, '0');
    }

    const imgData = ctx.getImageData(0, 0, canvas.width, canvas.height);
    const pixeles = imgData.data;
    const capacidad = canvas.width * canvas.height * 3 * N_LSB;
    if (bits.length > capacidad) {
        return alert("El nombre es demasiado largo para la capacidad de la imagen.");
    }

    let indice = 0;
    for (let i = 0; i < pixeles.length && indice < bits.length; i += 4) {
        for (let c = 0; c < 3 && indice < bits.length; c++) {
            const bit = Number(bits[indice]);
            pixeles[i + c] = (pixeles[i + c] & ~1) | bit;
            indice += N_LSB;
        }
    }
    ctx.putImageData(imgData, 0, 0);

    ponerEstado(`<b>Estado:</b> Firmada para "${nombre}" !! (texto con marco usando LSB con n=${N_LSB}).`);
}

function extraerLSB() {
    if (!imagenOriginal) return alert("No hay ninguna imagen cargada.");
    const pixeles = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
    const bytesFin = encoder.encode(FIN);
    const bytesExtraidos = [];
    let byteActual = 0;
    let contadorBits = 0;

    for (let i = 0; i < pixeles.length; i += 4) {
        for (let c = 0; c < 3; c++) {
            byteActual = (byteActual << 1) | (pixeles[i + c] & 1);
            contadorBits++;
            if (contadorBits === 8) {
                bytesExtraidos.push(byteActual);
                byteActual = 0;
                contadorBits = 0;

                if (bytesExtraidos.length >= bytesFin.length) {
                    let coincide = true;
                    for (let k = 0; k < bytesFin.length; k++) {
                        if (bytesExtraidos[bytesExtraidos.length - bytesFin.length + k] !== bytesFin[k]) {
                            coincide = false;
                            break;
                        }
                    }
                    if (coincide) {
                        const mensaje = decoder.decode(new Uint8Array(bytesExtraidos.slice(0, -bytesFin.length)));
                        ponerEstado(`<b>Firma LSB extraída:</b> ${mensaje}`);
                        return;
                    }
                }
            }
        }
    }
    ponerEstado("<b>Estado:</b> No se encontró ninguna firma LSB.");
}

function descargarPNG() {
    if (!imagenOriginal) return;
    const base = nombreImagenActual.replace(/\.[^.]+$/, '') || 'imagen';
    const enlace = document.createElement('a');
    enlace.download = `firmado_${base}.png`;
    enlace.href = canvas.toDataURL('image/png');
    enlace.click();
}

document.getElementById('btnFirmar').onclick = firmarImagen;
document.getElementById('btnExtraer').onclick = extraerLSB;
document.getElementById('btnDescargar').onclick = descargarPNG;

cargarContenidos();