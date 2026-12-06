# Bot de Avisos de YouTube a Discord (Gratis y sin programar)

Este proyecto avisa automáticamente a un canal de **Discord** cada vez que subes un **nuevo video** o inicias un **directo en vivo** en YouTube, enviando una tarjeta visual (Embed) con el título, el enlace y la miniatura.

- **100% gratis**: corre directamente en **GitHub Actions** cada 10 minutos, sin tener tu PC encendida ni pagar un servidor 24/7.
- **Sin API keys de YouTube**: detecta nuevos videos mediante el feed RSS oficial del canal y los directos en vivo revisando su página `/live`, evitando límites de cuota y dobles notificaciones.
- **Seguro en repositorio público**: tus datos sensibles (como la URL del Webhook de Discord) **nunca** se escriben en los archivos del repositorio; se guardan encriptados dentro de **GitHub Secrets**.

---

## Guía paso a paso (~5 minutos)

### Paso 1: Copia este proyecto a tu cuenta de GitHub

1. Inicia sesión en tu cuenta de [GitHub](https://github.com/).
2. En la parte superior derecha de esta página, haz clic en **"Use this template"** → **"Create a new repository"** (si aparece disponible) o en **"Fork"**.
3. Elige un nombre para tu repositorio (por ejemplo, `bot-youtube-discord`).
4. **Recomendación:** deja la visibilidad en **Public** (Público).
   - En repositorios públicos, **GitHub Actions tiene minutos gratuitos ilimitados**.
   - Aunque el código sea visible, nadie podrá ver tus claves ni tu Webhook porque irán guardados en Secrets encriptados.

---

### Paso 2: Consigue tus datos de YouTube y Discord

Necesitarás dos datos obligatorios y uno opcional:

1. **`YOUTUBE_CHANNEL_ID`** *(obligatorio — empieza por `UC...`)*:
   - Abre tu canal de YouTube en el navegador.
   - Haz clic en la descripción del canal o en **Más información** (o **Acerca de**).
   - Pulsa **Compartir canal** → **Copiar ID del canal**.
   - Tendrá un formato parecido a `UCxxxxxxxxxxxxxxxxxxxxxx`.

2. **`DISCORD_WEBHOOK_URL`** *(obligatorio)*:
   - Abre Discord y ve al canal de texto donde quieres recibir los avisos.
   - Haz clic en el icono de engranaje (**Editar canal** / **Configuración del canal**).
   - Ve a **Integraciones** → **Webhooks** → **Nuevo webhook**.
   - Opcionalmente cambia su nombre y foto, y haz clic en **Copiar URL del webhook**.

3. **`DISCORD_ROLE_ID`** *(opcional — para mencionar a alguien)*:
   - Si quieres avisar a todos: usa `@everyone` o `@here`.
   - Si quieres mencionar un rol específico:
     1. En Discord ve a **Ajustes de usuario** (engranaje abajo a la izquierda) → **Avanzado** → activa **Modo desarrollador**.
     2. Ve a **Ajustes del servidor** → **Roles**, haz clic derecho sobre el rol deseado y elige **Copiar ID del rol** (será un número largo como `123456789012345678`).
   - Si prefieres que el bot publique sin hacer ping, no crees este secret.

---

### Paso 3: Carga los datos en GitHub Secrets

1. En **tu copia del repositorio** en GitHub, ve a la pestaña **Settings** (Configuración).
2. En el menú lateral izquierdo, entra a **Secrets and variables** → **Actions**.
3. Haz clic en el botón verde **New repository secret** para agregar cada uno:

| Name | Ejemplo | Obligatorio | Para qué sirve |
| --- | --- | --- | --- |
| `YOUTUBE_CHANNEL_ID` | `UCxxxxxxxxxxxxxxxxxxxxxx` | Sí | ID del canal de YouTube a vigilar |
| `DISCORD_WEBHOOK_URL` | `https://discord.com/api/webhooks/12345/abcde...` | Sí | Dirección privada donde se envían los avisos |
| `DISCORD_ROLE_ID` | `123456789012345678` o `@everyone` | No | Rol o mención al inicio del mensaje |

> **Nota:** El archivo de automatización (`.github/workflows/youtube_notify.yml`) ya viene configurado con permiso de escritura (`contents: write`) para que el propio bot actualice `state.json` y no repita avisos.

---

### Paso 4: Activa Actions y haz tu primera prueba manual

1. Ve a la pestaña **Actions** de tu repositorio.
   - **Importante si hiciste Fork:** por seguridad, GitHub desactiva las automatizaciones en forks nuevos. Si ves un botón verde que dice **"I understand my workflows, go ahead and enable them"**, haz clic en él.
2. En el menú de la izquierda, haz clic en **YouTube Discord Notifier**.
3. Haz clic en el botón **Run workflow** (a la derecha) y luego confirma pulsando el botón verde **Run workflow**.
4. Espera unos **30 segundos** y recarga la página:
   - Verás un **check verde** (`✅`) junto a la ejecución.
   - Revisa tu canal de Discord: debería haber llegado el primer mensaje de prueba con tu video más reciente (o directo activo).
   - A partir de ese momento, el bot revisará tu canal automáticamente cada 10 minutos.

---

## Preguntas Frecuentes (FAQ)

### ¿Es seguro dejar mi repositorio en Público?
**Sí.** El único dato privado es `DISCORD_WEBHOOK_URL`, y al guardarlo en **GitHub Secrets** queda encriptado: ni siquiera tú podrás volver a leerlo desde la web, y GitHub lo oculta automáticamente si apareciera en los registros. Lo único que guarda el archivo público `state.json` son los IDs públicos de tus últimos videos/directos en YouTube para recordar qué ya avisó.

### ¿Por qué la primera ejecución avisó de mi último video ya publicado?
Cuando estrenas el bot, `state.json` empieza vacío (`null`). En esa primera ejecución, el script notifica únicamente **el último video publicado** (sin enviar todos tus videos antiguos) para que puedas comprobar de inmediato que tu Webhook y tus menciones funcionan bien en Discord. A partir de la segunda ejecución, solo avisará cuando subas algo nuevo o inicies un directo.

*(Si prefieres evitar incluso ese primer aviso, antes de ejecutar el workflow edita `state.json` en GitHub y cambia `"last_video_id": null` por el ID de tu último video, por ejemplo `"last_video_id": "dQw4w9WgXcQ"`).*

### ¿Puedo usar un repositorio Privado sin gastar los 2.000 minutos gratis al mes?
Sí. Las cuentas gratuitas de GitHub incluyen **2.000 minutos/mes** para repositorios privados. Como cada ejecución tarda cerca de 20-30 segundos:
- Cada 10 minutos (`*/10`) son unas 4.320 ejecuciones al mes (~1.500–2.200 minutos), por lo que podrías acercarte al límite.
- Para ir sobrado en un repo **Privado**, cambia la frecuencia a **cada 30 minutos** (solo ~700 minutos/mes):
  1. En GitHub, abre el archivo `.github/workflows/youtube_notify.yml`.
  2. Haz clic en el icono del lápiz (**Edit this file**).
  3. Busca la línea:
     ```yaml
     - cron: '*/10 * * * *'
     ```
     y cámbiala por:
     ```yaml
     - cron: '*/30 * * * *'
     ```
  4. Pulsa **Commit changes...** para guardar.
