# Notificador de YouTube a Discord (GitHub Actions)

Bot liviano en Python pensado para ejecutarse gratis cada 10 minutos en **GitHub Actions**, sin usar la API de YouTube ni gastar cuota. Detecta nuevos videos subidos (vía RSS) y directos en vivo (`/live`), evitando dobles notificaciones y guardando el último estado en `state.json`.

## Estructura del proyecto

```text
.
├── .github/
│   └── workflows/
│       └── youtube_notify.yml
├── .gitignore
├── main.py
├── README.md
├── requirements.txt
└── state.json
```

## 1. Obtener los datos necesarios

- **`YOUTUBE_CHANNEL_ID`**: abre tu canal en YouTube, ve a **Más información** (o **Acerca de**) → **Compartir canal** → **Copiar ID del canal** (empieza por `UC...`).
- **`DISCORD_WEBHOOK_URL`**: en Discord, ve a **Configuración del canal** → **Integraciones** → **Webhooks** → **Nuevo webhook** → **Copiar URL del webhook**.
- **`DISCORD_ROLE_ID`** *(opcional)*:
  - Para mencionar un rol específico: activa el **Modo desarrollador** en Discord (*Ajustes de usuario → Avanzado*), haz clic derecho sobre el rol → **Copiar ID del rol** (ejemplo: `123456789012345678`).
  - Para mencionar a todos: escribe `@everyone`.
  - Si no quieres menciones, deja el secret vacío o no lo crees.

## 2. Configurar Secrets en GitHub

1. Sube este proyecto a un repositorio de GitHub (público o privado).
2. En tu repositorio, ve a **Settings** → **Secrets and variables** → **Actions**.
3. Haz clic en **New repository secret** y agrega los siguientes secrets:

| Nombre | Obligatorio | Valor de ejemplo |
| --- | --- | --- |
| `YOUTUBE_CHANNEL_ID` | Sí | `UCxxxxxxxxxxxxxxxxxxxxxx` |
| `DISCORD_WEBHOOK_URL` | Sí | `https://discord.com/api/webhooks/...` |
| `DISCORD_ROLE_ID` | No | `123456789012345678` o `@everyone` |

> **Permisos del workflow**: `.github/workflows/youtube_notify.yml` ya incluye `permissions: contents: write` para poder guardar automáticamente los cambios de `state.json` en el repositorio.

## 3. Probarlo manualmente

1. Ve a la pestaña **Actions** de tu repositorio en GitHub.
2. En el menú izquierdo, selecciona **YouTube Discord Notifier**.
3. Haz clic en **Run workflow** → **Run workflow**.
4. Espera unos segundos a que termine la ejecución:
   - Si el canal tiene un video reciente o un directo activo, verás el Embed en Discord y un commit automático actualizando `state.json`.
   - En ejecuciones posteriores, solo enviará aviso cuando aparezca un video nuevo o inicie un nuevo directo.

## Notas útiles

- **Primera ejecución**: como `state.json` inicia con `"last_video_id": null`, la primera vez notificará únicamente el **último video publicado** (para comprobar que el webhook funciona) sin spamear videos antiguos. Si prefieres omitir ese primer aviso, edita `state.json` colocando manualmente el ID de tu último video antes de subirlo.
- **Frecuencia del `cron`**: el workflow está programado cada 10 minutos (`*/10 * * * *`), aunque en picos de carga GitHub Actions puede retrasar ligeramente la ejecución automática.
