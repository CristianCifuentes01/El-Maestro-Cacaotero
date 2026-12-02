<p align="center">
  <img src="../static/img/logo-maestro-cacaotero.png" alt="El Maestro Cacaotero" width="160"/>
</p>

<h1 align="center">El Maestro Cacaotero</h1>
<p align="center"><strong>Manual de Usuario — Simulador Web de Secado de Cacao</strong></p>

---

## 1. ¿Qué es El Maestro Cacaotero?

El Maestro Cacaotero es una aplicación web que apoya la decisión de **cómo secar un lote de cacao fermentado** que llega a planta con exceso de humedad. A partir de la masa y la humedad medidas, calcula cuánta agua hay que retirar y **simula dos métodos de secado** — al sol en patio y secado mecánico — comparando el **tiempo** y el **costo** de cada uno bajo el clima vigente.

La decisión que el operador confirma queda **registrada, versionada y auditable**: puede consultarse después, sabiendo con qué datos se tomó y quién la tomó.

## 2. Acceso a la aplicación

**URL de producción:**

```
https://elmaestrocacaotero.duckdns.org/acceso/login/
```

Al abrir la URL aparece la pantalla de inicio de sesión. Puede ingresar con usuario y contraseña, o usar los **perfiles de demostración** descritos abajo, pensados para explorar la aplicación con distintos roles sin tener que recordar contraseñas.

### Perfiles de demostración (`seed_tumaco`)

Todos los perfiles de prueba comparten la contraseña `cacao2026`.

| Usuario | Rol | Planta | Para qué sirve |
|---|---|---|---|
| `operador_tumaco` | Operador de planta | Planta Tumaco | Registrar recepciones, simular, comparar, confirmar y rectificar decisiones. |
| `responsable_tumaco` | Responsable de proceso | Planta Tumaco | Consultar el historial, validar parámetros/clima y rectificar decisiones con motivo obligatorio. |
| `admin_tumaco` | Administrador | Planta Tumaco | Publicar nuevas versiones de parámetros (`U`, `Hf`), tarifas y equipos de secado. |
| `operador_arauca` | Operador de planta | Planta Arauca | Demuestra el aislamiento entre plantas: no puede ver datos de Tumaco. |

En la barra superior de la aplicación hay un selector rápido para alternar entre estos perfiles sin cerrar sesión, útil para comparar lo que ve cada rol.

## 3. Roles y qué puede hacer cada uno

| Acción | Operador | Responsable de proceso | Administrador |
|---|:---:|:---:|:---:|
| Registrar recepción de un lote | ✔ | | ✔ |
| Ejecutar simulaciones | ✔ | | ✔ |
| Confirmar o rectificar una decisión | ✔ | ✔ | ✔ |
| Consultar historial y auditoría | ✔ | ✔ | ✔ |
| Publicar parámetros, tarifas y equipos | | | ✔ |
| Importar clima (CSV IDEAM o manual) | ✔ | ✔ | ✔ |

Cada usuario pertenece a **una sola planta**. El sistema impide ver o modificar datos de otra planta aunque se conozca la URL exacta del recurso: el servidor lo rechaza con un error de acceso denegado.

## 4. El flujo completo, paso a paso

El uso normal de la aplicación recorre seis pantallas en orden. A continuación se explica cada una.

### Pantalla 1 · Recepción

Es la puerta de entrada. Aquí se registra lo que llegó a planta:

- **Código de lote.**
- **Fecha de recepción.**
- **Masa evaluada (kg)** y si es el lote completo o una fracción de él.
- **Humedad inicial medida (%)**, en base húmeda.

Al guardar, el sistema evalúa automáticamente la humedad contra el **umbral de recepción (U)** vigente de la planta:

- Si la humedad es **igual o menor** al umbral, el lote queda marcado como **conforme, sin necesidad de secado adicional**, y esa conformidad se registra directamente en el historial.
- Si la humedad **supera** el umbral, el lote pasa a la siguiente pantalla para simular su secado.

### Pantalla 2 · Preparación

Muestra, para la fracción recién registrada, el **umbral vigente (U)**, la **humedad objetivo (Hf)** y la fecha prevista de inicio del secado. Si la fracción requiere secado, aquí se habilita el botón para pasar a la simulación.

### Pantalla 3 · Simulación

Antes de calcular, el sistema pregunta **qué clima usar**:

1. **Probar un escenario predefinido** — un supuesto hipotético de referencia, Soleado o Nublado/Lluvioso.
2. **Usar la última observación disponible del IDEAM** — un dato climático real importado previamente en Configuración.

Se eligen también el **patio solar** y el **secador mecánico** sobre los que se quiere comparar (cada planta puede tener varios equipos configurados). Al ejecutar, el motor de cálculo corre ambos métodos con la misma fracción, el mismo objetivo de humedad y la misma tarifa vigente.

> Si la observación del IDEAM elegida no es de hoy, el sistema pide una confirmación explícita antes de usarla, para que no se simule sin darse cuenta con un dato climático desactualizado.

### Pantalla 4 · Comparación

Presenta lado a lado los dos métodos, con:

- Agua por retirar y masa final estimada.
- Duración: jornadas/horas activas y días calendario.
- Energía eléctrica consumida (si aplica).
- Costo desglosado: electricidad, mano de obra, combustible y otros costos.
- Cuál alternativa **termina antes** y cuál **cuesta menos**, cuando ambas son comparables.

> Si un equipo no tiene registrada su potencia eléctrica, su costo total aparece como **indeterminado** en vez de mostrar un número incorrecto, y la comparación económica entre métodos se suprime para ese caso — nunca se inventa un dato que no se puede calcular.

### Pantalla 5 · Decisión

El operador elige un método (la elección es provisional hasta confirmar), revisa el resumen final y confirma. Al confirmar:

- La decisión queda **vigente** para esa fracción.
- Un **doble clic accidental** en "Confirmar" no crea dos decisiones: el sistema reconoce que es la misma acción y devuelve el mismo registro.
- Si **otro operador** ya confirmó una decisión para la misma fracción mientras tanto, el sistema avisa del conflicto y muestra cuál es la decisión vigente, en lugar de sobrescribirla en silencio.

**Rectificar una decisión ya confirmada** es posible, pero exige escribir un **motivo obligatorio**. La decisión anterior no se borra: queda marcada como sustituida y enlazada a la nueva, para que el historial completo se pueda reconstruir.

### Pantalla 6 · Historial

Permite buscar decisiones por código de lote, rango de fechas, método o estado (vigentes o también sustituidas). Al abrir el detalle de una decisión se ven:

- Los valores **exactamente con los que se calculó** en su momento (masa, humedad, tarifa, equipo, clima), aunque esos valores hayan cambiado después en Configuración.
- La cadena completa de rectificaciones, si las hubo, con su motivo y quién las hizo.
- Una verificación de que el cálculo histórico **se puede reproducir** con esos mismos datos congelados.

## 5. Configuración (solo Administrador para publicar cambios)

Desde el panel de Configuración se gestionan los valores que alimentan toda simulación:

- **Parámetros de humedad:** el umbral de recepción (U) y la humedad objetivo (Hf). Deben cumplir siempre `0 < Hf ≤ U < 100 %`; el sistema rechaza cualquier combinación que no lo cumpla.
- **Tarifas:** costo eléctrico (COP/kWh) y costo laboral (COP/hora), entre otros.
- **Clima:**
  - **Importar CSV del IDEAM** (formato DHIME), que el sistema valida: detecta variables faltantes y rechaza registros duplicados y contradictorios para la misma fecha y hora.
  - **Registrar un escenario manual**, cuando no se cuenta con un CSV a la mano.

Cada vez que se publica un cambio, **no se sobrescribe lo anterior**: se crea una **versión nueva**. Las simulaciones ya ejecutadas siguen mostrando los valores de la versión vigente en el momento en que se calcularon, nunca los de la versión más reciente.

## 6. Auditoría

La pantalla de Auditoría muestra la bitácora de eventos de la planta: quién inició sesión, quién registró una recepción, quién ejecutó una simulación, quién confirmó o rectificó una decisión y quién publicó una nueva versión de parámetros o tarifas. Es un registro de solo lectura: no se puede editar ni borrar.

## 7. Preguntas frecuentes

**¿Qué pasa si dos operadores intentan decidir lo mismo al mismo tiempo?**
Gana quien confirma primero. El segundo recibe un aviso de conflicto y ve la decisión que ya quedó vigente, en vez de que su clic sobrescriba la del compañero sin que nadie se entere.

**¿Puedo cambiar una decisión ya confirmada?**
Sí, mediante una **rectificación**, siempre con un motivo escrito. Queda registrada como una decisión nueva, vinculada a la anterior.

**Si cambio la tarifa eléctrica, ¿se recalculan las simulaciones viejas?**
No. Cada simulación conserva la tarifa y los parámetros con los que se ejecutó. El cambio solo aplica a las simulaciones nuevas, de ahí en adelante.

**¿Por qué un equipo no muestra costo total?**
Porque le falta un dato necesario para calcularlo (por ejemplo, la potencia eléctrica). El sistema prefiere mostrar "indeterminado" antes que un número inventado.

**¿Puedo ver datos de otra planta?**
No. El acceso está separado por planta a nivel de servidor, no solo de pantalla: aunque se intente entrar por URL directa a un recurso de otra planta, el sistema lo deniega.

## 8. Glosario breve

| Término | Significado |
|---|---|
| **Fracción** | Porción evaluada de un lote (puede ser el lote completo o una parte), con su propia masa y humedad medidas. |
| **Umbral de recepción (U)** | Humedad máxima aceptada sin necesidad de secado adicional. |
| **Humedad objetivo (Hf)** | Humedad a la que se quiere dejar el cacao tras el secado. |
| **Agua por retirar (W)** | Cantidad de agua, en kg, que hay que quitarle a la fracción para llegar a Hf. |
| **Decisión vigente** | La única decisión activa en este momento para una fracción. |
| **Rectificación** | Reemplazo con motivo de una decisión vigente por otra. |

---

<p align="center"><em>El Maestro Cacaotero · Manual de Usuario</em></p>
