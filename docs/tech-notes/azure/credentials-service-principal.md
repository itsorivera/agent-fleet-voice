Aquí tienes el paso a paso exacto para obtener los valores desde **Azure Portal**, configurar tu archivo `.env` en local, adaptar el código y finalmente transferir todo a un contenedor Docker sin necesidad de `az login`.

El mecanismo que permite esto mediante variables de entorno es un **Service Principal (App Registration)** en Microsoft Entra ID.

---

## Paso 1: Obtener las credenciales en Azure Portal

Para que tu aplicación se identifique por sí misma, necesitas crear una identidad propia para la app en Azure Portal y darle permisos sobre tu recurso de Foundry.

### 1.1. Crear la App Registration (Service Principal)
1. Entra a [Azure Portal](https://portal.azure.com/).
2. En la barra de búsqueda superior, escribe **Microsoft Entra ID** y selecciónalo.
3. En el menú izquierdo, ve a **App registrations** (Registros de aplicaciones) y haz clic en **New registration** (Nuevo registro).
4. Dale un nombre (por ejemplo: `foundry-voice-app`) y haz clic en **Register**.
5. En la pantalla de información general (**Overview**), copia dos valores:
   - **Application (client) ID** $\rightarrow$ este será tu `AZURE_CLIENT_ID`.
   - **Directory (tenant) ID** $\rightarrow$ este será tu `AZURE_TENANT_ID`.

### 1.2. Crear el Client Secret (Contraseña de la app)
1. En el menú izquierdo de tu registro de aplicación, entra en **Certificates & secrets** (Certificados y secretos).
2. Pestaña **Client secrets** $\rightarrow$ haz clic en **New client secret**.
3. Añade una descripción (ej. `local-docker-secret`), elige la expiración y dale a **Add**.
4. **Copia de inmediato el valor de la columna `Value`** (¡Atención: no el *Secret ID*!). Este valor solo se muestra una vez y será tu `AZURE_CLIENT_SECRET`.

### 1.3. Asignar permisos sobre el recurso de Azure AI Foundry
Tu app ya existe, pero ahora necesita permiso para usar el agente de Foundry:

1. En Azure Portal, busca tu recurso de **Azure AI Foundry** (o el servicio cognitivo asociado a tu proyecto).
2. En el menú lateral del recurso, entra a **Access Control (IAM)** (Control de acceso).
3. Haz clic en **Add** $\rightarrow$ **Add role assignment** (Agregar asignación de roles).
4. Selecciona el rol: **Azure AI Developer** (o en su defecto *Cognitive Services User*).
5. En la pestaña **Members**, marca *User, group, or service principal*, haz clic en **Select members**, busca por el nombre de tu app (`foundry-voice-app`) y selecciónala.
6. Haz clic en **Review + assign** para guardar los cambios.

### 1.4. Obtener el endpoint del proyecto en Azure AI Foundry
1. Entra al portal de [Azure AI Foundry](https://ai.azure.com/).
2. Entra a tu proyecto.
3. En el menú lateral izquierdo, ve a **Management center** (o **Project settings** / Configuración del proyecto).
4. En la sección de propiedades verás el **Project endpoint** (o la cadena de conexión / endpoint). Cópialo: será tu `PROJECT_ENDPOINT`.

---

## Paso 2: Configurar tu archivo `.env` local

En la raíz de tu proyecto (o junto al script), crea o edita tu archivo `.env` con las variables exactas que el SDK de Azure (`DefaultAzureCredential`) reconoce de forma nativa:

```env
# Variables que el SDK de Azure Identity detecta automáticamente:
AZURE_TENANT_ID="tu-directory-tenant-id"
AZURE_CLIENT_ID="tu-application-client-id"
AZURE_CLIENT_SECRET="el-valor-del-secret-que-copiaste"

# Variables que utiliza tu script:
PROJECT_ENDPOINT="https://<tu-recurso>.services.ai.azure.com/api/projects/<nombre-proyecto>"
AZURE_VOICELIVE_AGENT_ID="chat-agent"
```

---

## Paso 3: Modificar el código Python

Ajusta tu archivo `voice_client.py` para sustituir `AzureCliCredential` por `DefaultAzureCredential`. Al ejecutar `load_dotenv()`, esas variables quedan en el entorno del sistema y `DefaultAzureCredential` las toma automáticamente:

```python
# 1. Modifica la importación
from azure.identity import DefaultAzureCredential

# ... (el resto de tus funciones y código se mantienen igual) ...

def main() -> None:
    configure_console()
    load_environment()  # <-- Esto carga las variables del archivo .env

    parser = argparse.ArgumentParser(description="Cliente speech-to-speech para un Foundry Voice Agent.")
    parser.add_argument("--agent", default=os.environ.get("AZURE_VOICELIVE_AGENT_ID", DEFAULT_AGENT))
    args = parser.parse_args()

    endpoint = resolve_project_endpoint()

    print("=" * 60)
    print("🎙️  FOUNDRY VOICE AGENT - SPEECH TO SPEECH")
    print("=" * 60)
    print(f"Proyecto: {endpoint}")
    print(f"Agente  : {args.agent}")

    # 2. Usa DefaultAzureCredential() aquí:
    with AIProjectClient(endpoint=endpoint, credential=DefaultAzureCredential()) as project:
        agent = project.agents.get(agent_name=args.agent)
        # ... resto del código intacto ...
```

Para probarlo en tu máquina: abre una terminal, **no ejecutes `az login`** (o ejecuta `az logout`), corre `python voice_client.py` y verás que se autentica directamente con los datos de tu `.env`.

---

## Paso 4: Empaquetar y pasar las variables a Docker / Kubernetes

Cuando crees la imagen Docker, **nunca hagas `COPY .env` dentro de la imagen** para evitar exponer tus credenciales en el registro de contenedores.

### 4.1. En Dockerfile básico
```dockerfile
FROM python:3.11-slim

# Dependencias para sounddevice / ALSA en Linux
RUN apt-get update && apt-get install -y libasound2-dev libportaudio2 gcc && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY voice_client.py .

CMD ["python", "voice_client.py"]
```

### 4.2. Ejecutar con Docker pasando el `.env`
Ejecutas el contenedor inyectándole las variables de entorno desde tu archivo local con la bandera `--env-file`:

```bash
docker run --rm -it \
  --device /dev/snd \
  --env-file .env \
  mi-agente-voz
```

### 4.3. Despliegue en Kubernetes
En Kubernetes, guardas esas variables en un `Secret` y las expones al pod como variables de entorno del sistema:

```yaml
apiVersion: v1
kind: Secret
metadata:
  name: foundry-credentials
type: Opaque
stringData:
  AZURE_TENANT_ID: "tu-directory-tenant-id"
  AZURE_CLIENT_ID: "tu-application-client-id"
  AZURE_CLIENT_SECRET: "tu-client-secret"
  PROJECT_ENDPOINT: "https://<tu-recurso>.services.ai.azure.com/api/projects/<nombre-proyecto>"
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: voice-agent-deployment
spec:
  replicas: 1
  template:
    spec:
      containers:
        - name: voice-agent
          image: tu-registro.azurecr.io/mi-agente-voz:latest
          envFrom:
            - secretRef:
                name: foundry-credentials
```

Al arrancar dentro del contenedor en Kubernetes o Docker, `DefaultAzureCredential` leerá esas variables del entorno del sistema de inmediato sin requerir configuración manual adicional ni `az login`.