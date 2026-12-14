// ARCHIVO JAVASCRIPT - carrusel de vídeos ( del Servidor de Contenidos) y firma de imágenes con marco
// Usa los endpoints del servidor web: /listar y /desbloquear (vídeos e imágenes pasan por el sistema DRM)

const video = document.getElementById('video');
const infoVideo = document.getElementById('infoVideo');
const canvas = document.getElementById('lienzo');
const ctx = canvas.getContext('2d'); // Contexto 2D: es el "pincel" para dibujar y leer píxeles en el canvas
const estado = document.getElementById('estado');

// n = 1 bit menos significativo por canal RGB (es suficiente para ocultar texto sin que se note visualmente)

const N_LSB = 1;
const FIN = "######"; // Marca de fin para saber dónde dejar de leer bits al extraer la firma
const encoder = new TextEncoder(); // Convierte texto a bytes
const decoder = new TextDecoder(); //Convierte bytes de vuelta a texto legible

let videos = [];
let indiceVideo = 0;
let peticion = 0; // Contador de turno para ignorar respuestas antiguas si el usuario cambia rápido de vídeo
let imagenOriginal = null;
let nombreImagenActual = "";
let marcoListo = false;

const marco = new Image();
marco.onload = () => { marcoListo = true; };
marco.src = `marco.png?t=${Date.now()}`; // añade la hora en milisegundos para evitar que el navegador use una versión vieja guardada en caché

function ponerEstado(html) {
    estado.innerHTML = html;
}

// Pide el fichero al sistema DRM (UA -> Servidor de Contenidos -> licencia -> CDM) y devuelve su URL.
// Básicamente actúa como intermediario o guardaespaldas: ¿ Eres válido para recibir el contenido?...e
// Se envía el nombre del usuario: el Servidor de Contenidos lo escribe como marca de agua en las imágenes.

async function rutaDesbloqueada(nombre) {
    const usuario = document.getElementById('nombreFirma').value.trim() || 'anonimo'; // recoge el la firma para el user, sino anonimo
    // encodeURIComponent protege espacios y caracteres especiales para que no rompan la URL
    const datos = await (await fetch(`/desbloquear?archivo=${encodeURIComponent(nombre)}&usuario=${encodeURIComponent(usuario)}`)).json();
    if (!datos.ok) throw new Error(datos.error);
    return `${datos.url}?t=${Date.now()}`; // actualiza la url si ha habido cambios
}

// funcion que carga los contenidos del servidor de contenidos por la CDM

async function cargarContenidos() {
    try {
        const datos = await (await fetch('/listar')).json(); // guarda los datos al hacer el listar en json

        videos = datos.videos;
        if (videos.length === 0) { // si no hay nada...
            infoVideo.textContent = 'No hay vídeos disponibles en el servidor de contenidos.';
        } else { // sino, se muestra
            mostrarVideo(0, false);
        }

        const contenedor = document.getElementById('miniaturas');
        contenedor.innerHTML = '';
        if (datos.imagenes.length === 0) { // tampoco si no detecta imagenes
            contenedor.textContent = 'No hay imágenes en el servidor de contenidos.';
            ponerEstado('<b>Estado:</b> Sin imágenes para firmar.');
        } else { // si realmente hay...
            datos.imagenes.forEach((nombre) => { // para cada imagen..´
                // se otorga un elemento boton como miniatura con su titulo y alternativo... 
                const btn = document.createElement('button');
                btn.className = 'miniatura';
                btn.title = nombre;
                const mini = document.createElement('img');
                mini.alt = nombre;
                // luego se carga el contenido de la carpetas /contenidos para poner las imagenes 
                rutaDesbloqueada(nombre).then((url) => { mini.src = url; }).catch(() => {});
                btn.appendChild(mini);
                btn.onclick = () => cargarImagenContenidos(nombre, btn);
                contenedor.appendChild(btn);
            });
            contenedor.firstElementChild.click(); // Selecciona automáticamente la primera miniatura al abrir la web
        }
    } catch (err) {
        infoVideo.textContent = `Error: no se pudieron listar los contenidos (${err.message}).`;
        ponerEstado(`<b>Error:</b> No se pudieron listar los contenidos (${err.message}).`);
    }
}

// Parte del carrousel de videos : el servidor valida la clave (claves.enc) y devuelve la URL del vídeo descifrado
// Esta parte tarda bastante por el proceso que le lleva el usuario a validarse ( el tiempo desde que se pulsa el boton hasta ver el video)
async function mostrarVideo(i, reproducir) {
    if (videos.length === 0) return;

    // Para cambiar entre videos -> ciclico ( usado en criptografia )
    // si estás en el vídeo 0 y das atrás (i = -1), (-1 + N) % N te lleva al último
    indiceVideo = (i + videos.length) % videos.length;
    const nombre = videos[indiceVideo];

    // Control de petada de videos: cada clic coge un "aviso" (mio). Si pulsas 3 veces seguidas,
    // cuando lleguen las respuestas de los clics anteriores tendrán mio !== peticion y se descartarán
    // esto es por si alguien le da por pulsar los botones muchisimo.<<
    const mio = ++peticion;

    infoVideo.textContent = `${indiceVideo + 1} / ${videos.length} · ${nombre} (Cargando...)`; // mensaje para que cargue

    try { // aqquí se ejecuta el método de introducir el video
        const url = await rutaDesbloqueada(nombre);
        if (mio !== peticion) return; // Si ya pediste otro vídeo mientras este se descifraba, aborta

        infoVideo.textContent = `${indiceVideo + 1} / ${videos.length} · ${nombre}`;
        video.src = url;
        if (reproducir) video.play().catch(() => {}); // reproducir auto
    } catch (err) { // sino se puede pues error. 
        infoVideo.textContent = `Error: ${err.message}`;
    }
}
// botonsitos
document.getElementById('anterior').onclick = () => mostrarVideo(indiceVideo - 1, true);
document.getElementById('siguiente').onclick = () => mostrarVideo(indiceVideo + 1, true);

// FIRMA DE IMÁGENES: la imagen llega del sistema DRM, ya con la marca de agua del usuario
// Esta funcion carga especificante la imagen para firmarla
function cargarImagenContenidos(nombre, boton) {
    const img = new Image();
    img.onload = () => { // cuando se carga, se recogen los metadatos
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
    ponerEstado(`<b>Estado:</b> Solicitando ${nombre} al sistema DRM...`); // se solicita al DRM
    rutaDesbloqueada(nombre) // al coger la ruta
        .then((url) => { img.src = url; })
        .catch((err) => ponerEstado(`<b>Error:</b> ${err.message}`));
}

// Carga una foto local del ordenador/móvil directamente en el navegador sin subirla al servidor
// es útil por si queremos la propia nuestra, que es la gracia.

document.getElementById('subirImagen').onchange = function (e) {
    const archivo = e.target.files[0];
    if (!archivo) return;

    // Crea una URL temporal en memoria (blob:...) que apunta al archivo elegido en tu dispositivo
    const urlTemporal = URL.createObjectURL(archivo);
    const img = new Image();

    img.onload = () => { // igual que la funcion anterior pero con la del dispositivo
        imagenOriginal = img;
        nombreImagenActual = archivo.name;
        canvas.width = img.width;
        canvas.height = img.height;
        ctx.drawImage(img, 0, 0);

        document.querySelectorAll('.miniatura').forEach(m => m.classList.remove('activa'));
        ponerEstado(`<b>Estado:</b> Imagen local "${archivo.name}" cargada (${img.width}x${img.height} px).`);
        URL.revokeObjectURL(urlTemporal); // Libera esa URL de la RAM una vez dibujada en el canvas
    };

    img.onerror = () => {
        ponerEstado(`<b>Error:</b> No se pudo abrir la imagen seleccionada.`);
        URL.revokeObjectURL(urlTemporal);
    };

    img.src = urlTemporal; // ponerla
};

// Aqui se firma la imagen, filosofía al de drawImage y aplhacomposite
function firmarImagen() {
    if (!imagenOriginal) return alert("No hay ninguna imagen cargada.");
    const nombre = document.getElementById('nombreFirma').value.trim();
    if (!nombre) return alert("Introduce un nombre para la firma.");

    // Primero ---> redibujar la imagen original limpia
    canvas.width = imagenOriginal.width;
    canvas.height = imagenOriginal.height;
    ctx.drawImage(imagenOriginal, 0, 0);

    // Superponer marco.png
    if (marcoListo) {
        ctx.drawImage(marco, 0, 0, canvas.width, canvas.height);
    }

    // Tercero es -> Dibujar texto visible con el nombre dentro del hueco de la foto (sombra negra + texto blanco encima)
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

    // ESTEGANOGRAFÍA LSB (n = 1): ocultar firma invisible en los píxeles
    // Convierte "Nombre######" en una cadena larga de ceros y unos (8 bits por cada byte)
    // Esencial para introducir nuestra marca de agua interna
    // con uno está bien para no perder calidad 

    const bytes = encoder.encode(nombre + FIN);
    let bits = "";
    for (const b of bytes) {
        bits += b.toString(2).padStart(8, '0');
    }

    // imgData.data es un array plano con 4 valores por píxel: [R, G, B, Alpha, R, G, B, Alpha, ...]
    const imgData = ctx.getImageData(0, 0, canvas.width, canvas.height);
    const pixeles = imgData.data;
    const capacidad = canvas.width * canvas.height * 3 * N_LSB; // 3 canales útiles (RGB) por píxel para exportar luego sin pérdidas
    if (bits.length > capacidad) {
        return alert("El nombre es demasiado largo para la capacidad de la imagen.");
    }

    let indice = 0;
    for (let i = 0; i < pixeles.length && indice < bits.length; i += 4) { // Avanza de 4 en 4 (píxel a píxel)
        for (let c = 0; c < 3 && indice < bits.length; c++) { // Solo toca c = 0, 1, 2 (R, G, B); ignora Alpha (c = 3)
            const bit = Number(bits[indice]);
            // Operaciones a nivel de bit un tantito complejas:
            // (valor 1) pone a 0 el último bit del color (ej. 11010101 -> 11010100)
            // | bit coloca ahí nuestro 0 o 1 sin cambiar el color más de ±1 tono (imperceptible)
            pixeles[i + c] = (pixeles[i + c] & ~1) | bit;
            indice += N_LSB;
        }
    }
    ctx.putImageData(imgData, 0, 0); // Vuelca los píxeles ya modificados de vuelta al canvas

    ponerEstado(`<b>Estado:</b> Firmada para "${nombre}" !! (texto con marco usando LSB con n=${N_LSB}).`);
}
// para extraer la firma usando LSB
function extraerLSB() {
    if (!imagenOriginal) return alert("No hay ninguna imagen cargada.");
    // aquí nada, se coge la imagen ( pixeles ) y se definen variables
    const pixeles = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
    const bytesFin = encoder.encode(FIN);
    const bytesExtraidos = [];
    let byteActual = 0;
    let contadorBits = 0;

    for (let i = 0; i < pixeles.length; i += 4) { // operacion inversa a la funcion anterior
        for (let c = 0; c < 3; c++) {
            // (pixeles[i + c] & 1) extrae el último bit del canal;
            // (byteActual << 1) desplaza los bits a la izquierda para ir reconstruyendo el byte de 8 bits
            byteActual = (byteActual << 1) | (pixeles[i + c] & 1); // aritmetica de desplazamiento de bits
            contadorBits++;

            if (contadorBits === 8) { // Ya hemos reunido 1 byte completo
                bytesExtraidos.push(byteActual);
                byteActual = 0;
                contadorBits = 0;

                // Comprueba si los últimos 6 bytes leídos coinciden con la marca de fin "######"
                if (bytesExtraidos.length >= bytesFin.length) { // importante!!
                    let coincide = true;
                    for (let k = 0; k < bytesFin.length; k++) {
                        if (bytesExtraidos[bytesExtraidos.length - bytesFin.length + k] !== bytesFin[k]) {
                            coincide = false;
                            break;
                        }
                    }
                    if (coincide) {// si coincide...
                        // Recorta "######" del final y traduce los bytes anteriores a texto UTF-8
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

// a la hora de descargar la imagen sin pérdidas

function descargarPNG() {
    if (!imagenOriginal) return;
    // Quita la extensión original para no generar nombres como "firmado_foto.jpg.png"
    const base = nombreImagenActual.replace(/\.[^.]+$/, '') || 'imagen';
    const enlace = document.createElement('a');
    enlace.download = `firmado_${base}.png`;
    // Exporta obligatoriamente en PNG (sin compresión con pérdida): si se guardara en JPG,
    // la compresión alteraría los píxeles y destruiría los bits ocultos de la firma LSB
    enlace.href = canvas.toDataURL('image/png');
    enlace.click();
}

document.getElementById('btnFirmar').onclick = firmarImagen;
document.getElementById('btnExtraer').onclick = extraerLSB;
document.getElementById('btnDescargar').onclick = descargarPNG;

cargarContenidos();