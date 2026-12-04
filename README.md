# api-pasajes

API REST que simula la compra y venta de pasajes de buses interurbanos: buscar viajes, elegir asientos, reservar, pagar y anular. Usa FastAPI y SQLite.

## Puesta en marcha (PowerShell)

Requiere Python 3.12 o superior.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m app.seed                  # datos de ejemplo para 14 días
.venv\Scripts\python -m uvicorn app.main:app --reload
```

- Interfaz de prueba: <http://127.0.0.1:8000/>
- Documentación interactiva: <http://127.0.0.1:8000/docs>

El seed se puede repetir; solo agrega los viajes que falten. Pruebas: `.venv\Scripts\python -m pytest`

## Interfaz de prueba

Permite buscar un viaje, elegir asientos en el mapa del bus, reservar, simular un pago aprobado o rechazado y anular pasajes. "Rellenar con datos de prueba" completa el formulario y "Actividad de la API" muestra cada llamada con su JSON.

La reserva o el pasaje abierto queda en la dirección de la página, así que se puede recargar sin perderlo. Con "Consultar código" se abre una reserva completa o, si el código es de un pasaje, solo ese pasaje.

Si se corta la conexión al reservar o pagar, basta con pulsar de nuevo el botón: no se reserva ni se cobra dos veces.

## Endpoints

Todos llevan el prefijo `/api/v1`.

| Método y ruta | Función |
|---|---|
| `GET /configuracion` | Zona horaria y máximo de asientos por reserva |
| `GET /ciudades` | Listar ciudades |
| `GET /viajes?origen_id=&destino_id=&fecha=&pasajeros=` | Buscar viajes |
| `GET /viajes/{id}` | Detalle de un viaje |
| `GET /viajes/{id}/asientos` | Mapa de asientos |
| `POST /reservas` | Reservar asientos |
| `GET /reservas/{codigo}` | Consultar una reserva |
| `DELETE /reservas/{codigo}` | Cancelar una reserva sin pagar |
| `POST /reservas/{codigo}/pagos` | Pagar y emitir los pasajes |
| `GET /pasajes/{codigo}` | Consultar un pasaje |
| `POST /pasajes/{codigo}/anulacion` | Anular un pasaje con reembolso |

## Ejemplo de compra

```powershell
$api = "http://127.0.0.1:8000/api/v1"
$ciudades = Invoke-RestMethod "$api/ciudades"
$origen = ($ciudades | Where-Object nombre -eq "Santiago").id
$destino = ($ciudades | Where-Object nombre -eq "Temuco").id
$fecha = (Get-Date).AddDays(1).ToString("yyyy-MM-dd")

$viajes = Invoke-RestMethod "$api/viajes?origen_id=$origen&destino_id=$destino&fecha=$fecha"
$viaje = $viajes[0].id
$asientos = Invoke-RestMethod "$api/viajes/$viaje/asientos"
$asiento = ($asientos | Where-Object disponible)[0].id

$cuerpo = @{
  viaje_id = $viaje
  email = "ana@example.com"
  pasajeros = @(@{ asiento_id = $asiento; nombre = "Ana Soto"; documento = "12345678-5" })
} | ConvertTo-Json -Depth 3
$reserva = Invoke-RestMethod "$api/reservas" -Method Post -ContentType "application/json" `
  -Headers @{ "Idempotency-Key" = [guid]::NewGuid().ToString() } -Body $cuerpo

$pago = Invoke-RestMethod "$api/reservas/$($reserva.codigo)/pagos" -Method Post `
  -ContentType "application/json" -Headers @{ "Idempotency-Key" = [guid]::NewGuid().ToString() } `
  -Body '{"token_pago": "tok_aprobado"}'

Invoke-RestMethod "$api/pasajes/$($pago.pasajes[0])"
Invoke-RestMethod "$api/pasajes/$($pago.pasajes[0])/anulacion" -Method Post
```

## Reglas

- **Reserva:** bloquea los asientos 10 minutos. Si no se paga, vence y se liberan. Reservar varios asientos es todo o nada.
- **Pago simulado:** `tok_aprobado` aprueba y `tok_rechazado` rechaza (402). No envíes datos de tarjetas.
- **`Idempotency-Key`:** obligatoria al pagar y opcional, pero recomendada, al reservar. Si se pierde la respuesta, repetir la solicitud con la misma clave no cobra ni reserva de nuevo; al reservar, devuelve la reserva en su estado actual. Tras un pago rechazado, reintenta con otra.
- **Anulación:** por pasaje, hasta 4 horas antes de la salida, con reembolso del 85 %.
- **Acceso:** no hay usuarios. El código de una reserva da acceso a ella y a todos sus pasajes; el de un pasaje, solo a ese pasaje.
- **Fechas:** se buscan y se muestran en la zona configurada, por defecto la de Chile (`America/Santiago`).

## Errores

Tienen siempre la misma forma; los de validación agregan `detalles`:

```json
{"error": {"codigo": "ASIENTO_NO_DISPONIBLE", "mensaje": "Asientos no disponibles: 7"}}
```

| HTTP | `codigo` |
|---|---|
| 402 | `PAGO_RECHAZADO` |
| 404 | `NO_ENCONTRADO` |
| 409 al reservar | `ASIENTO_NO_DISPONIBLE`, `VIAJE_YA_SALIO`, `CLAVE_REUTILIZADA` |
| 409 al pagar | `RESERVA_EXPIRADA`, `RESERVA_NO_PENDIENTE`, `CLAVE_REUTILIZADA` |
| 409 al cancelar | `RESERVA_NO_PENDIENTE` |
| 409 al anular | `PASAJE_YA_ANULADO`, `PASAJE_NO_EMITIDO`, `FUERA_DE_PLAZO` |
| 422 | `DATOS_INVALIDOS` |
| 500 | `ERROR_INTERNO` |
| 503 | `SERVICIO_OCUPADO`: la base de datos está ocupada; reintenta tras los segundos de `Retry-After` |

Una ruta o un método que no existe responde `HTTP_404` o `HTTP_405`.

## Configuración

Variables de entorno o archivo `.env`:

| Variable | Valor inicial |
|---|---|
| `PASAJES_DATABASE_URL` | `sqlite:///./pasajes.db` |
| `PASAJES_MONEDA` | `CLP` |
| `PASAJES_ZONA_HORARIA` | `America/Santiago` |
| `PASAJES_MINUTOS_RESERVA` | `10` |
| `PASAJES_MAX_ASIENTOS_RESERVA` | `6` |
| `PASAJES_HORAS_MINIMAS_ANULACION` | `4` |
| `PASAJES_PORCENTAJE_REEMBOLSO` | `85` |

## Estructura

- `app/routers`: traducen HTTP
- `app/services`: reglas de negocio
- `app/models.py`: tablas. La clave primaria de `ocupaciones` (viaje, asiento) impide vender dos veces un asiento
- `app/db.py`: conexión y transacciones
- `app/static`: interfaz de prueba, sin framework ni compilación
