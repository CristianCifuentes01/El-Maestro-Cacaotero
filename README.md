# El Maestro Cacaotero — Simulador Web de Secado de Cacao (Versión 1.1)

Aplicación web modular con Django, motor de simulación termodinámico en Python puro (`motor/`) con precisión `decimal.Decimal` y sistema de diseño **Agroindustrial Precision** para apoyar la decisión operativa de secado al sol vs. secador mecánico en la planta de **Chocolate Tumaco**.

## Ejecución Rápida en Desarrollo Local

Desde PowerShell en la carpeta del proyecto:

```powershell
# 1. Activar el entorno virtual ya creado
.\.venv\Scripts\Activate.ps1

# 2. Aplicar migraciones y cargar datos del Caso Chocolate Tumaco (si se reinicia la BD)
python manage.py migrate
python manage.py seed_tumaco

# 3. Iniciar el servidor web local
python manage.py runserver
```

Abra en el navegador: http://127.0.0.1:8000/

## Perfiles de Demostración Preconfigurados (`seed_tumaco`)

Puede alternar con un solo clic entre los perfiles usando el selector en la barra superior o iniciando sesión con la contraseña `cacao2026`:

| Usuario | Rol | Planta | Permisos Principales |
| :--- | :--- | :--- | :--- |
| `operador_tumaco` | Operador de planta | Planta Tumaco (Línea A) | Registrar recepción, evaluar umbral, simular, comparar, confirmar y rectificar decisiones. |
| `responsable_tumaco` | Responsable de proceso | Planta Tumaco (Línea A) | Consultar historial inmutable, validar parámetros/clima y rectificar decisiones con motivo obligatorio. |
| `admin_tumaco` | Administrador | Planta Tumaco (Línea A) | Publicar nuevas versiones de parámetros (`U`, `Hf`), tarifas (`COP/kWh`, `COP/h`), equipos y clima CSV. |
| `operador_arauca` | Operador de planta | Planta Arauca (Línea B) | Demuestra el aislamiento por planta en servidor (`RF-01`: HTTP 403 al consultar lotes de otra planta). |

## Ejecución de Pruebas Automatizadas

```powershell
.\.venv\Scripts\pytest.exe -v
```

Incluye:
- `tests/motor/test_caso_100kg.py`: Verifica el caso sintético de 100 kg al 12% BH (`U=8%`, `Hf=7,5%`), tanto en **Sol Favorable** (`$20.000 COP` vs `$21.676 COP`) como en **Escenario Lluvioso** (`$40.000 COP` vs `$21.676 COP`), igualdad con el umbral (`RF-03`) y supresión de comparación de costo total ante falta de potencia (`RF-07`).
- `tests/integracion/test_permisos_planta.py`: Verifica bloqueo `403 Forbidden` en servidor entre plantas (`RF-01`).
- `tests/integracion/test_versionado.py`: Verifica que nuevas versiones de tarifas/parámetros no alteran simulaciones históricas (`RF-04`) y valida el lector CSV del portal DHIME del IDEAM (`RF-05`).
- `tests/integracion/test_concurrencia.py`: Verifica idempotencia ante doble clic, conflicto concurrente `409 Conflict` (`RF-08`) y rectificaciones encadenadas con motivo obligatorio (`RF-09`).
