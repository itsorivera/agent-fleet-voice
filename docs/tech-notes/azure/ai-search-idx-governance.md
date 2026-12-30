## 1. ¿Para qué sirven los Tags en Azure AI Search?

El mensaje que ves te indica que los *Tags* (etiquetas) son pares `clave:valor` asignados al recurso. En una arquitectura de IA empresarial cumplen tres funciones indispensables:

1. **FinOps y Asignación de Costos (Chargeback/Showback):**
   Un servicio de AI Search dedicado (Basic o Standard) genera un costo fijo mensual ($75 – $250+ USD) [1]. Con etiquetas como `CostCenter: CC-AGENT-FINANCE` o `Project: Fleet-Voice`, el equipo de finanzas puede agrupar el consumo en Microsoft Cost Management y facturárselo al departamento correspondiente.
2. **Ciclo de Vida y Gobernanza:**
   Etiquetas como `Environment: Production`, `DataClassification: Confidential` o `Owner: team-ia@empresa.com` permiten que herramientas de automatización identifiquen qué recursos pueden apagarse en fines de semana o cuáles requieren auditorías de seguridad obligatorias.
3. **Filtros Operativos:**
   Permiten buscar y filtrar recursos rápidamente en Azure Portal o vía Azure CLI en suscripciones con cientos de componentes.

---

## 2. ¿Cómo creo índices en diferentes Resource Groups desde un AI Search?

Aquí hay un principio fundamental del modelo de recursos de Azure que debes tener muy claro como arquitecto:

> **No es posible crear un índice en un Resource Group distinto al del servicio de AI Search.** [1], [3]

### ¿Por qué?
- El **Servicio de Azure AI Search** es un recurso ARM (*Azure Resource Manager*) de primer nivel (`Microsoft.Search/searchServices`) que reside físicamente en un Resource Group específico [1].
- Los **Índices** (`indexes`), **Indexadores** y **Sinónimos** son objetos del **Plano de Datos (Data Plane)** que viven *dentro* del motor de almacenamiento del servicio de búsqueda; no son recursos ARM independientes con su propio Resource ID en Azure Portal [1], [3].

### ¿Cómo se resuelve esto en un entorno multi-equipo?
Si tienes el AI Search en `rg-ai-shared-services` y los proyectos de los equipos en `rg-agent-team-a`, `rg-agent-team-b`, etc., aplicas el **patrón de conexión compartida**:

1. **Todos los índices se crean dentro del mismo servicio de AI Search**, usando convenciones de nombres para aislar (por ejemplo: `idx-finance-docs`, `idx-voiceops-kb`, `idx-hr-policies`).
2. **Acceso RBAC granular por plano de datos:**
   Otorga a la identidad administrada o Service Principal de cada equipo el rol adecuado (por ejemplo, *Search Index Data Reader* o *Search Index Data Contributor*) **con ámbito específico a su índice**, evitando que el Equipo A pueda consultar o modificar el índice del Equipo B.
3. **Consumo desde Foundry:**
   En cada proyecto de Foundry (`rg-agent-team-a`), creas una **Connection** que apunta al endpoint del AI Search centralizado (`https://<search-service>.search.windows.net`) y especificas el nombre del índice que le corresponde consumir como herramienta de conocimiento (*Knowledge Tool*) [1], [3].

---

## 3. ¿Qué implica activar el cifrado con CMK (Customer-Managed Keys)?

Por defecto, Azure cifra todos los datos en reposo (índices, diccionarios, metadatos) utilizando **claves administradas por Microsoft (MMK - Microsoft-Managed Keys)**. Esto es transparente, automático y no tiene costo adicional [1], [2].

Activar **CMK (Customer-Managed Keys)** significa que tú suministras y controlas la clave de cifrado maestra (*Key Encryption Key*) alojada en un **Azure Key Vault** o en un **Managed HSM** [2], [3].

A continuación tienes los pros, contras e implicaciones que debes sopesar como arquitecto:

### Tabla de Trade-offs: MMK vs. CMK

| Factor | **Por Defecto (MMK)** | **Con CMK Activado** |
| :--- | :--- | :--- |
| **Control de la clave** | Gestionada íntegramente por Azure [1]. | Control total del cliente en su propio Key Vault [2]. |
| **Revocación de acceso** | No disponible bajo demanda. | **Inmediata (Kill switch):** Si deshabilitas o borras la clave en Key Vault, el índice se vuelve inaccesible de forma instantánea [1], [2]. |
| **Rotación de claves** | Automática por Azure. | Configurable manualmente o con políticas de autorrotación en Key Vault [2], [3]. |
| **Complejidad operativa** | Nula. | Alta: requiere configurar Managed Identity en el Search Service con permisos `wrapKey` y `unwrapKey` sobre Key Vault [2], [3]. |
| **Impacto en Costos** | Gratis. | Requiere pagar las operaciones del Azure Key Vault (o el costo elevado de un Managed HSM) [2]. |
| **Riesgo de indisponibilidad** | Ninguno por fallo humano. | **Crítico:** Si alguien borra la clave o elimina la política de acceso del Key Vault, el servicio de búsqueda quedará fuera de servicio y no podrá descifrar los datos [1], [2]. |

### Cifrado a nivel de Servicio vs. a nivel de Índice
En Azure AI Search puedes aplicar CMK de dos formas [2], [3]:
- **A nivel de Servicio (Service-wide):** Cifra absolutamente todo el almacenamiento subyacente del servicio con una clave del Key Vault [1], [2].
- **A nivel de Índice individual:** Permite que el índice de Finanzas use una clave `key-finance` y el de Operaciones use `key-ops`, aislando criptográficamente los datos de cada cliente o departamento dentro del mismo clúster de búsqueda [2], [3].

---

## Recomendación Arquitectónica

- **Tags:** Configúralos desde el primer día (`CostCenter`, `Project`, `Environment`) para evitar dolores de cabeza con facturación compartida cuando escales los 3 equipos.
- **Índices:** Mantén un servicio centralizado de AI Search, crea índices nombrados por dominio y utiliza RBAC de plano de datos para que cada proyecto consuma solo su base de conocimiento [1].
- **CMK:** **No lo actives** a menos que tengas un requerimiento regulatorio o de cumplimiento explícito (HIPAA, PCI-DSS, sector bancario/defensa) que exija que la empresa controle el ciclo de vida de las claves criptográficas [1], [2]. Para la mayoría de proyectos de IA y MVPs, el cifrado nativo de Microsoft (MMK) es suficiente, seguro y elimina el riesgo de interrupciones accidentales de servicio [1].

---

## Referencias Oficiales de Microsoft

1. **Políticas y cumplimiento de cifrado para Azure AI Search:**
   - [Microsoft Learn: Built-in Policy Definitions for Azure AI Search](https://learn.microsoft.com/en-us/azure/search/policy-reference): Detalla las definiciones de política oficiales para auditar y exigir CMK en reposo [1], [2].
2. **Cifrado con Customer-Managed Keys en Azure AI Search:**
   - [Microsoft Learn: Configure customer-managed keys for data encryption](https://learn.microsoft.com/en-us/azure/search/samples-dotnet): Guía paso a paso sobre cómo vincular Azure Key Vault / Managed HSM a nivel de servicio y de índice [2], [3].
3. **Novedades de seguridad y soporte de Managed HSM:**
   - [Microsoft Learn: What's New in Foundry IQ and Azure AI Search](https://learn.microsoft.com/en-us/azure/search/whats-new): Explica la compatibilidad de CMK con módulos de seguridad de hardware dedicados y mejores prácticas de custodia [2].

   Tu razonamiento como arquitecto es impecable: **lo ideal sería poder etiquetar cada índice individualmente para que la factura desglosara el costo exacto de cada equipo**. 

Sin embargo, aquí te encuentras con una de las limitaciones más importantes del modelo de facturación de Azure: **en Azure los índices NO admiten tags de facturación ni emiten costos por separado** [1], [4].

A continuación te explico por qué ocurre esto técnicamente, por qué tu interfaz muestra *"There are no results found"* y cómo resuelven las empresas el reparto de costos entre equipos [1], [4].

---

## 1. ¿Por qué "There are no results found" en la pantalla de Tags?

En la captura de texto que compartes:
```text
There are no results found for the search term Project
There are no results found for the search term Owner
```

Esto **no es un error**. En el asistente de creación de Azure Portal, el campo de etiquetas te ofrece un menú desplegable de autocompletado con las etiquetas que ya existen en tu suscripción [4]. Al escribir `Project` u `Owner`, Azure simplemente te dice: *"No existe aún ninguna etiqueta registrada con ese nombre en tu tenant"*. 

Simplemente debes terminar de escribir la palabra y presionar **Enter** o tabular para que se cree el nuevo tag [4].

---

## 2. ¿Por qué NO puedes poner Tags en los Índices para ver sus costos?

En Azure existen dos planos claramente separados [1], [4]:

1. **Control Plane (Azure Resource Manager - ARM):** 
   Es el nivel donde viven los recursos facturables de Azure (como tu servicio de búsqueda `search-shared-service`, tus máquinas virtuales o tu Storage Account). **Solo los recursos de ARM admiten Tags y aparecen como líneas independientes en la factura de Azure** [4].
2. **Data Plane (Plano de Datos):**
   Los índices son archivos de base de datos internos dentro del servicio de búsqueda. **Azure no los reconoce como recursos de ARM**. Para la factura de Azure, el índice no existe; solo existe el servicio completo [1], [4].

### Cómo te cobra Azure AI Search en la realidad
- Si creas un AI Search nivel **Basic ($75 USD/mes)** o **Standard ($250 USD/mes)**, Azure te cobra una tarifa plana mensual fija por el clúster entero, sin importar si tienes 1 índice, 10 índices o ninguno [1], [4].
- La factura de Azure únicamente dice:
  ```text
  Azure AI Search (search-shared-service): $249.98 USD
  Tag: [El tag que pusiste al crear el servicio]
  ```
  **No hay ningún desglose nativo en Azure Cost Management que diga cuánto consumió el índice de Finanzas vs. el de RRHH** [1], [4].

---

## 3. Las 2 Opciones de Arquitectura para el Reparto de Costos

Si tu objetivo de gobernanza es que el Equipo A pague por su uso y el Equipo B por el suyo, tienes dos patrones arquitectónicos posibles:

### Opción A: Servicios de AI Search Dedicados por Equipo (Aislamiento Total de Costo)
En lugar de un único servicio de búsqueda compartido, cada equipo despliega su propio AI Search dentro de su Resource Group:
```text
rg-agent-team-a  -->  ai-search-team-a  (Tag: Project=Team-A)  --> Factura: $75/mes a Team A
rg-agent-team-b  -->  ai-search-team-b  (Tag: Project=Team-B)  --> Factura: $75/mes a Team B
```
- **Ventaja:** Cada equipo ve exactamente su costo en su Resource Group y no hay disputas de facturación [1], [4].
- **Desventaja:** Duplicas el costo base ($$75 \times 2 = $150$$ USD/mes en Basic, o peor aún, $$250 \times 2 = $500$$ USD/mes en Standard) pagando por capacidad ociosa [1], [4].

### Opción B: Servicio Compartido + "Showback" basado en Almacenamiento (Recomendado)
Mantienes un solo clúster Standard ($250 USD) compartido para los 3 equipos. En este caso, el tag del servicio se pone al Área de IA (ej. `Department: AI-Platform`).

Para repartir el costo internamente a final de mes, el Área de IA consulta las métricas de uso de los índices mediante la API de gestión [1], [4]:
1. Consultas el tamaño en MB/GB que ocupa cada índice dentro del servicio:
   - Índice Finanzas: **60%** del almacenamiento total ocupado.
   - Índice Voz/Operaciones: **30%**.
   - Índice RRHH: **10%**.
2. Calculas el prorrateo contable (*chargeback/showback*) multiplicando ese porcentaje por los $250 USD del servicio compartido [1], [4].

---

## Conclusión Práctica

Los tags en la pantalla que estás viendo sirven para identificar **quién es el dueño del clúster de búsqueda completo** (por ejemplo, el Área Central de IA que lo administra) [4].

Si cada equipo necesita recibir su propia factura de Azure sin cálculos manuales de prorrateo, el camino técnico inevitable es **crear un servicio de AI Search independiente en el Resource Group de cada equipo** (usando la modalidad **Serverless** para que solo paguen por lo que consulten y no tengan un costo fijo elevado) [1], [4].

---

## Referencias Oficiales de Microsoft

1. **Estructura de costos y tiers de Azure AI Search:**
   - [Microsoft Learn: Choose a pricing tier for Azure AI Search](https://learn.microsoft.com/en-us/azure/search/search-sku-tier): Documenta cómo se factura el servicio por unidades de partición/réplica fijas en lugar de por índices individuales [1].
2. **Conceptos de administración de índices en Foundry IQ:**
   - [Microsoft Learn: Documentación de Azure AI Search (Foundry IQ)](https://learn.microsoft.com/en-us/azure/search/): Explica la jerarquía donde los índices son objetos del plano de datos administrados dentro del servicio [2], [3].
3. **Monitoreo de almacenamiento por índice:**
   - [Microsoft Learn: Monitoreo y métricas de Azure AI Search](https://learn.microsoft.com/en-us/azure/search/search-explorer): Métodos para inspeccionar el tamaño en bytes consumido por cada índice para propósitos de reporte interno [4].