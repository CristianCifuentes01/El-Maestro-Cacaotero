"""Cálculo de conservación de materia seca y agua por retirar (W)."""
from decimal import Decimal
from .tipos import EntradaBalance, ResultadoBalance

CIEN = Decimal("100")
CERO = Decimal("0")
UNO = Decimal("1")


def calcular_balance(entrada: EntradaBalance) -> ResultadoBalance:
    """
    Calcula materia seca, masa final estimada y agua por retirar (W).
    Regla:
      - Dividir el porcentaje ingresado entre 100 una sola vez.
      - Materia seca = Mi * (1 - Hi)
      - Masa final estimada = materia seca / (1 - Hf)
      - Agua por retirar W = Mi - masa final = Mi * (Hi - Hf) / (1 - Hf)
    """
    mi = Decimal(str(entrada.masa_inicial_kg))
    hi_pct = Decimal(str(entrada.humedad_inicial_pct))
    hf_pct = Decimal(str(entrada.humedad_objetivo_pct))
    u_pct = Decimal(str(entrada.umbral_recepcion_pct))

    if mi <= CERO:
        raise ValueError("La masa evaluada debe ser mayor que cero.")
    if not (CERO < hi_pct < CIEN):
        raise ValueError("La humedad inicial debe estar en el rango (0, 100).")
    if not (CERO < hf_pct <= u_pct < CIEN):
        raise ValueError("Configuración inválida: se exige 0 < Hf <= U < 100 %.")

    hi = hi_pct / CIEN
    hf = hf_pct / CIEN
    u = u_pct / CIEN

    requiere_secado = hi > u
    materia_seca = mi * (UNO - hi)

    if not requiere_secado or hi <= hf:
        return ResultadoBalance(
            masa_inicial_kg=mi,
            humedad_inicial_fraccion=hi,
            humedad_objetivo_fraccion=hf,
            umbral_recepcion_fraccion=u,
            requiere_secado=requiere_secado,
            materia_seca_kg=materia_seca,
            masa_final_kg=mi,
            agua_por_retirar_kg=CERO,
        )

    masa_final = materia_seca / (UNO - hf)
    agua_por_retirar = mi - masa_final

    return ResultadoBalance(
        masa_inicial_kg=mi,
        humedad_inicial_fraccion=hi,
        humedad_objetivo_fraccion=hf,
        umbral_recepcion_fraccion=u,
        requiere_secado=True,
        materia_seca_kg=materia_seca,
        masa_final_kg=masa_final,
        agua_por_retirar_kg=agua_por_retirar,
    )
