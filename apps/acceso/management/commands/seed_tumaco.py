"""Comando para poblar datos iniciales del Caso Chocolate Tumaco y lotes verificables."""
from decimal import Decimal
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from apps.acceso.models import Planta, RolUsuario, Usuario
from apps.configuracion.adaptadores.ideam_csv import TZ_COLOMBIA, clasificar_por_regla_proyecto
from apps.configuracion.models import (
    EquipoSecado,
    EscenarioClimaTipo,
    InstantaneaClima,
    OrigenClimaTipo,
    Tarifa,
    TipoEquipo,
    VersionParametros,
)
from apps.decisiones.services import confirmar_o_rectificar_decision, ejecutar_simulacion
from apps.recepcion.services import registrar_fraccion_y_evaluar_umbral


class Command(BaseCommand):
    help = "Inicializa plantas, perfiles (Operador, Responsable, Administrador), equipos, tarifas y el caso sintético 100 kg."

    @transaction.atomic
    def handle(self, *args, **options):
        # 1. Crear Plantas (Tumaco Principal y Arauca Secundaria para pruebas RF-01)
        planta_tumaco, _ = Planta.objects.get_or_create(
            codigo="PL-TUMACO",
            defaults={
                "nombre": "Planta Tumaco (Línea A)",
                "municipio": "Tumaco, Nariño",
                "activa": True,
            },
        )
        planta_arauca, _ = Planta.objects.get_or_create(
            codigo="PL-ARAUCA",
            defaults={
                "nombre": "Planta Arauca (Línea B)",
                "municipio": "Saravena, Arauca",
                "activa": True,
            },
        )

        # 2. Crear Usuarios por Rol y Planta
        perfiles = [
            ("operador_tumaco", "Maritza", "Quiñones", RolUsuario.OPERADOR, "Operadora de Secado", planta_tumaco, False),
            ("responsable_tumaco", "Carlos", "Preciado", RolUsuario.RESPONSABLE, "Responsable de Proceso", planta_tumaco, False),
            ("admin_tumaco", "Andrés", "Angulo", RolUsuario.ADMINISTRADOR, "Administrador de Planta", planta_tumaco, True),
            ("operador_arauca", "Jorge", "Villamizar", RolUsuario.OPERADOR, "Operador Planta Arauca", planta_arauca, False),
        ]
        usuarios = {}
        for username, fname, lname, rol, cargo, planta, is_staff in perfiles:
            u, creado = Usuario.objects.get_or_create(
                username=username,
                defaults={
                    "first_name": fname,
                    "last_name": lname,
                    "rol": rol,
                    "cargo": cargo,
                    "planta": planta,
                    "is_staff": is_staff,
                    "is_superuser": is_staff,
                },
            )
            if creado:
                u.set_password("cacao2026")
                u.save()
            usuarios[username] = u

        # 3. Parámetros Vigentes en Tumaco (U = 8.00 %, Hf = 7.50 %) y Arauca
        for pl in (planta_tumaco, planta_arauca):
            if not VersionParametros.objects.filter(planta=pl).exists():
                VersionParametros.objects.create(
                    planta=pl,
                    version=1,
                    umbral_recepcion_pct=Decimal("8.00"),
                    humedad_objetivo_pct=Decimal("7.50"),
                    fuente="NTC 1252 / Caso Sintético Chocolate Tumaco (Sección 4)",
                    aprobado_por_proceso=True,
                    vigente=True,
                    creado_por=usuarios["admin_tumaco"],
                )

            if not Tarifa.objects.filter(planta=pl).exists():
                Tarifa.objects.create(
                    planta=pl,
                    version=1,
                    tarifa_electrica_cop_kwh=Decimal("800.00"),
                    costo_laboral_cop_h=Decimal("10000.00"),
                    fuente="Factura CEDENAR 800 COP/kWh · Laboral 10.000 COP/h",
                    vigente=True,
                    creado_por=usuarios["admin_tumaco"],
                )

        # 4. Equipos de Secado en Tumaco (Caso verificable Sección 4 + equipo sin potencia para probar RF-07)
        patio_tumaco, _ = EquipoSecado.objects.get_or_create(
            planta=planta_tumaco,
            codigo="PAT-TUM-01",
            version=1,
            defaults={
                "nombre": "Bahía 01 · Marquesina Solar Pasiva Tumaco",
                "tipo": TipoEquipo.PATIO_SOL,
                "capacidad_max_kg": Decimal("450.00"),
                "carga_min_kg": Decimal("10.00"),
                "superficie_m2": Decimal("45.00"),
                "tasa_sol_favorable_kg_jornada": Decimal("2.5000"),
                "tasa_sol_lluvioso_kg_jornada": Decimal("1.2500"),
                "horas_trabajo_por_jornada": Decimal("1.00"),
                "fuente": "Calibración Marquesina Solar Tumaco (2,5 / 1,25 kg/jornada)",
                "vigente": True,
                "creado_por": usuarios["admin_tumaco"],
            },
        )

        secador_tumaco, _ = EquipoSecado.objects.get_or_create(
            planta=planta_tumaco,
            codigo="SEC-TUM-01",
            version=1,
            defaults={
                "nombre": "Secador Mecánico Eléctrico Tumaco Pro-100",
                "tipo": TipoEquipo.SECADOR_MECANICO,
                "capacidad_max_kg": Decimal("300.00"),
                "carga_min_kg": Decimal("10.00"),
                "tasa_mecanico_kg_h": Decimal("1.0000"),
                "potencia_kw": Decimal("3.000"),
                "horas_atencion_fijas": Decimal("1.00"),
                "horas_preparacion_tanda": Decimal("0.00"),
                "fuente": "Ficha técnica Secador Eléctrico 3 kW (1 kg agua/h)",
                "vigente": True,
                "creado_por": usuarios["admin_tumaco"],
            },
        )

        EquipoSecado.objects.get_or_create(
            planta=planta_tumaco,
            codigo="SEC-TUM-SIN-POT",
            version=1,
            defaults={
                "nombre": "Secador Auxiliar sin Medidor de Potencia",
                "tipo": TipoEquipo.SECADOR_MECANICO,
                "capacidad_max_kg": Decimal("250.00"),
                "carga_min_kg": Decimal("10.00"),
                "tasa_mecanico_kg_h": Decimal("1.0000"),
                "potencia_kw": None,
                "horas_atencion_fijas": Decimal("1.00"),
                "fuente": "Equipo en calibración sin potencia registrada",
                "vigente": True,
                "creado_por": usuarios["admin_tumaco"],
            },
        )

        # 5. Equipos de Secado e Instantánea Climática en Planta Arauca (para que también pueda simular)
        EquipoSecado.objects.get_or_create(
            planta=planta_arauca,
            codigo="PAT-ARA-01",
            version=1,
            defaults={
                "nombre": "Bahía 01 · Marquesina Solar Pasiva Arauca",
                "tipo": TipoEquipo.PATIO_SOL,
                "capacidad_max_kg": Decimal("450.00"),
                "carga_min_kg": Decimal("10.00"),
                "superficie_m2": Decimal("45.00"),
                "tasa_sol_favorable_kg_jornada": Decimal("2.5000"),
                "tasa_sol_lluvioso_kg_jornada": Decimal("1.2500"),
                "horas_trabajo_por_jornada": Decimal("1.00"),
                "fuente": "Calibración Marquesina Solar Arauca",
                "vigente": True,
                "creado_por": usuarios["admin_tumaco"],
            },
        )
        EquipoSecado.objects.get_or_create(
            planta=planta_arauca,
            codigo="SEC-ARA-01",
            version=1,
            defaults={
                "nombre": "Secador Mecánico Eléctrico Arauca Pro-100",
                "tipo": TipoEquipo.SECADOR_MECANICO,
                "capacidad_max_kg": Decimal("300.00"),
                "carga_min_kg": Decimal("10.00"),
                "tasa_mecanico_kg_h": Decimal("1.0000"),
                "potencia_kw": Decimal("3.000"),
                "horas_atencion_fijas": Decimal("1.00"),
                "horas_preparacion_tanda": Decimal("0.00"),
                "fuente": "Ficha técnica Secador Eléctrico 3 kW",
                "vigente": True,
                "creado_por": usuarios["admin_tumaco"],
            },
        )
        ahora_col = timezone.now().astimezone(TZ_COLOMBIA)
        fecha_med_hoy = ahora_col.replace(hour=11, minute=0, second=0, microsecond=0)
        clasif_arauca = clasificar_por_regla_proyecto(
            precipitacion_mm=Decimal("0.00"),
            humedad_relativa_pct=Decimal("76.00"),
        )
        clima_arauca = (
            InstantaneaClima.objects.filter(
                planta=planta_arauca,
                origen=OrigenClimaTipo.IDEAM_CSV,
                fecha_medicion__isnull=False,
            )
            .order_by("-fecha_medicion")
            .first()
        )
        if clima_arauca is None:
            InstantaneaClima.objects.create(
                planta=planta_arauca,
                estacion="IDEAM - Saravena Aeropuerto [37015010]",
                origen=OrigenClimaTipo.IDEAM_CSV,
                escenario=EscenarioClimaTipo.FAVORABLE,
                fecha_medicion=fecha_med_hoy,
                periodo_referencia=f"{fecha_med_hoy:%d/%m/%Y} (08:00 – 11:00 COT)",
                archivo_origen="dhime_arauca_inicial.csv",
                temperatura_media_c=Decimal("29.10"),
                humedad_relativa_pct=Decimal("76.00"),
                precipitacion_mm=Decimal("0.00"),
                radiacion_kwh_m2=None,
                es_observacion_unica=True,
                regla_clasificacion=clasif_arauca.regla_aplicada,
                fundamento_operador="",
                activa=True,
                creado_por=usuarios["admin_tumaco"],
            )

        # 6. Instantánea Climática IDEAM por defecto en Tumaco
        clasif_tumaco = clasificar_por_regla_proyecto(
            precipitacion_mm=Decimal("0.00"),
            humedad_relativa_pct=Decimal("82.00"),
        )
        clima_tumaco = (
            InstantaneaClima.objects.filter(
                planta=planta_tumaco,
                origen=OrigenClimaTipo.IDEAM_CSV,
                fecha_medicion__isnull=False,
            )
            .order_by("-fecha_medicion")
            .first()
        )
        if clima_tumaco is None:
            clima_tumaco = InstantaneaClima.objects.create(
                planta=planta_tumaco,
                estacion="IDEAM - Tumaco Aeropuerto La Florida [52055010]",
                origen=OrigenClimaTipo.IDEAM_CSV,
                escenario=EscenarioClimaTipo.FAVORABLE,
                fecha_medicion=fecha_med_hoy,
                periodo_referencia=f"{fecha_med_hoy:%d/%m/%Y} (08:00 – 11:00 COT)",
                archivo_origen="dhime_tumaco_inicial.csv",
                temperatura_media_c=Decimal("28.40"),
                humedad_relativa_pct=Decimal("82.00"),
                precipitacion_mm=Decimal("0.00"),
                radiacion_kwh_m2=None,
                es_observacion_unica=True,
                regla_clasificacion=clasif_tumaco.regla_aplicada,
                fundamento_operador="",
                activa=True,
                creado_por=usuarios["admin_tumaco"],
            )

        # 6. Crear Lotes de Demostración en Tumaco si no existen
        operador = usuarios["operador_tumaco"]
        responsable = usuarios["responsable_tumaco"]

        # Caso 1: LOT-TUM-2026-042 (Caso sintético Sección 4: 100 kg @ 12% -> Sol Favorable $20.000 vs Mecánico $21.676)
        if not planta_tumaco.lotes.filter(codigo="LOT-TUM-2026-042").exists():
            f_042 = registrar_fraccion_y_evaluar_umbral(
                planta=planta_tumaco,
                actor=operador,
                codigo_lote="LOT-TUM-2026-042",
                masa_evaluada_kg=Decimal("100.00"),
                humedad_inicial_pct=Decimal("12.00"),
                es_lote_completo=True,
                observaciones="Caso sintético verificable (Sección 4): 100 kg al 12% BH.",
            )
            sim_042 = ejecutar_simulacion(
                fraccion=f_042,
                planta=planta_tumaco,
                actor=operador,
                equipo_patio=patio_tumaco,
                equipo_secador=secador_tumaco,
                escenario_climatico="favorable",
                clima_base=clima_tumaco,
            )
            confirmar_o_rectificar_decision(
                fraccion_id=f_042.id,
                resultado_id=sim_042.resultado_sol.id,
                actor=operador,
                clave_idempotencia="seed-dec-042-v1",
                version_esperada=f_042.version_concurrencia,
                motivo="Escenario favorable en Tumaco: el secado al sol cuesta $20.000 COP frente a $21.676 COP del mecánico.",
            )

        # Caso 2: LOT-TUM-2026-040 (Con rectificación encadenada: Sol -> Lluvia súbita -> Rectificado a Mecánico)
        if not planta_tumaco.lotes.filter(codigo="LOT-TUM-2026-040").exists():
            f_040 = registrar_fraccion_y_evaluar_umbral(
                planta=planta_tumaco,
                actor=operador,
                codigo_lote="LOT-TUM-2026-040",
                masa_evaluada_kg=Decimal("100.00"),
                humedad_inicial_pct=Decimal("12.00"),
                es_lote_completo=True,
                observaciones="Lote con cambio de condición climática a lluvioso y rectificación documentada.",
            )
            sim_040 = ejecutar_simulacion(
                fraccion=f_040,
                planta=planta_tumaco,
                actor=operador,
                equipo_patio=patio_tumaco,
                equipo_secador=secador_tumaco,
                escenario_climatico="lluvioso",
                clima_base=clima_tumaco,
            )
            confirmar_o_rectificar_decision(
                fraccion_id=f_040.id,
                resultado_id=sim_040.resultado_sol.id,
                actor=operador,
                clave_idempotencia="seed-dec-040-v1",
                version_esperada=f_040.version_concurrencia,
                motivo="Asignación inicial a patio solar antes de precipitación.",
            )
            f_040.refresh_from_db()
            confirmar_o_rectificar_decision(
                fraccion_id=f_040.id,
                resultado_id=sim_040.resultado_mecanico.id,
                actor=responsable,
                clave_idempotencia="seed-dec-040-v2",
                version_esperada=f_040.version_concurrencia,
                motivo="Rectificación por escenario lluvioso (1,25 kg/jornada eleva el sol a $40.000 COP; mecánico es más económico a $21.676 COP).",
                es_rectificacion=True,
            )

        # Caso 3: LOT-TUM-2026-039 (Conforme en recepción: 8.0% <= umbral 8.0% -> Sin secado adicional)
        if not planta_tumaco.lotes.filter(codigo="LOT-TUM-2026-039").exists():
            registrar_fraccion_y_evaluar_umbral(
                planta=planta_tumaco,
                actor=operador,
                codigo_lote="LOT-TUM-2026-039",
                masa_evaluada_kg=Decimal("80.00"),
                humedad_inicial_pct=Decimal("8.00"),
                es_lote_completo=True,
                observaciones="Lote en igualdad con el umbral U = 8.0%. Conformidad directa sin secado adicional.",
            )

        # Caso 4: Lote en Planta Arauca para demostrar bloqueo entre plantas RF-01
        if not planta_arauca.lotes.filter(codigo="LOT-ARA-2026-001").exists():
            registrar_fraccion_y_evaluar_umbral(
                planta=planta_arauca,
                actor=usuarios["operador_arauca"],
                codigo_lote="LOT-ARA-2026-001",
                masa_evaluada_kg=Decimal("150.00"),
                humedad_inicial_pct=Decimal("11.50"),
                es_lote_completo=True,
                observaciones="Lote exclusivo de Planta Arauca.",
            )

        self.stdout.write(self.style.SUCCESS("Seed del Caso Chocolate Tumaco completado con éxito."))
