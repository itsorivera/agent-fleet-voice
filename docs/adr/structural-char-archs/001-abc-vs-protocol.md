
## ADR-001: Uso de `typing.Protocol` para puertos de salida puros

* **Estado:** Aceptado
* **Fecha:** 2026-12-30
* **Contexto:**
  Nuestro sistema de agentes de IA interactúa con tecnologías de alta volatilidad (proveedores de LLMs, motores de voz, *checkpointers* de estado, *embedders* y bases de datos). Para proteger la lógica de negocio en `core/` frente a cambios en SDKs o proveedores, aplicamos Arquitectura Hexagonal (Puertos y Adaptadores). Sin embargo, el uso de herencia tradicional (`ABC`) para definir contratos vacíos acopla innecesariamente los adaptadores de infraestructura a la jerarquía de clases del dominio.

* **Decisión:**
  Se adopta **`typing.Protocol` (subtipado estructural)** como el estándar oficial para definir todos los puertos de salida puros (ej. `OrderRepositoryPort`, `LLMProviderPort`, `STMProviderPort`, `AgentPort`). Los adaptadores **no** deben heredar ni importar el puerto; basta con que implementen las firmas de métodos exactas requeridas por el consumidor.

* **Consecuencias:**
  * **Positivas:**
    * **Mínima conascencia:** Se elimina el acoplamiento de herencia entre `infrastructure/` y `core/`.
    * **Testing simplificado:** Las pruebas unitarias pueden inyectar objetos *Fake* o *Mock* simples sin necesidad de heredar de clases base.
    * **Integración directa:** Clientes de librerías de terceros que ya cumplan con la firma pueden usarse directamente sin *wrappers* adicionales.
  * **Negativas / Riesgos:**
    * Python no arrojará un `TypeError` en tiempo de ejecución si un adaptador omite un método.
    * **Mitigación:** Es obligatorio ejecutar un analizador de tipos estático (`mypy` o `pyright`) en el *pipeline* de CI/CD y en el entorno local para validar los contratos antes de llegar a producción.

---

## ADR-002: Uso de `abc.ABC` para clases base con lógica compartida

* **Estado:** Aceptado
* **Fecha:** 2026-12-30
* **Contexto:**
  Aunque `Protocol` es ideal para contratos puros, existen escenarios en la capa de infraestructura donde múltiples adaptadores requieren exactamente la misma lógica transversal (por ejemplo: medición de latencia, manejo estandarizado de *retries*, *circuit breakers* o gestión común de sesiones HTTP). Duplicar esta lógica en cada adaptador aumenta el costo de mantenimiento y el riesgo de inconsistencias.

* **Decisión:**
  Se restringe el uso de **`abc.ABC` (subtipado nominal)** exclusivamente para implementar el patrón **Template Method** o clases base abstractas que provean comportamiento concreto compartido a sus subclases. Queda descartado el uso de `ABC` para definir interfaces o contratos vacíos.

* **Consecuencias:**
  * **Positivas:**
    * **Centralización de lógica transversal:** Evita la duplicación de código de infraestructura común (telemetría, reintentos) entre adaptadores similares.
    * **Validación en tiempo de ejecución:** Python garantiza mediante `@abstractmethod` que ninguna subclase pueda instanciarse si no implementa los métodos requeridos.
  * **Negativas / Riesgos:**
    * **Acoplamiento de herencia:** Las clases hijas quedan acopladas estructuralmente a la clase base, lo que aumenta la rigidez si los adaptadores comienzan a divergir en comportamiento.
    * **Mitigación:** Antes de crear una clase `ABC`, se debe evaluar si la lógica compartida realmente aplica a todos los adaptadores presentes y futuros; de lo contrario, se preferirá la composición o la duplicación controlada.