# Caja QR

Sistema de caja e inventario para ventas pagadas por transferencia.

1. Ingresá a la caja y cargá los productos, precios y unidades en **Stock**.
2. Armá el carrito en **Caja** y tocá **Generar QR**.
3. El comprador hace la transferencia, escanea el QR y adjunta la captura en la página de la venta.
4. La caja consulta los comprobantes cada tres segundos. Desde **Ventas**, podés abrir la captura, marcar el pago como verificado o registrar la entrega.
5. Al marcar la venta como entregada, el sistema descuenta las unidades en una sola transacción. Las ventas pendientes no reservan stock.

El enlace único de cada venta permite ver el detalle y su comprobante sin ingresar a la caja. Compartilo con el comprador de esa venta. La confirmación de la transferencia es manual.

## Prueba local

Con Python 3.12 y el módulo `venv` disponibles:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
CAJA_PASSWORD='elegí-tu-contraseña' .venv/bin/python -m flask --app app crear-usuarios
.venv/bin/python -m flask --app app run
```

El comando inicial crea `admin`, `vendedor1`, `vendedor2` y `vendedor3` e imprime sus contraseñas una vez. Las cuentas existentes se conservan. Abrí http://127.0.0.1:5000. El botón **Abrir venta** permite probar el recorrido del comprador en la misma computadora.

Para escanear el QR con el celular, conectá ambos equipos a la misma red de confianza y reiniciá la app con la IP local de la computadora:

```bash
CAJA_PUBLIC_URL='http://192.168.1.20:5000' \
  .venv/bin/python -m flask --app app run --host 0.0.0.0
```

El prototipo guarda ventas, productos y comprobantes en SQLite dentro de `instance/`. Cuando se configura PostgreSQL, la app usa el esquema `cajaqr` para guardar datos fuera de la instancia de Vercel.

## Catálogo de prueba

Ejecutá `.venv/bin/python demo_catalog.py` para agregar las variantes de ejemplo a la base local. Los precios y las cantidades son ficticios. Cada variante tiene su propio stock. Si un nombre y talle ya existen, se conserva ese registro.

Fotos de muestra de Unsplash: [remera](https://unsplash.com/photos/white-crew-neck-t-shirt-acn5ERAeSb4), [jean](https://images.unsplash.com/photo-1542272604-787c3835535d), [zapatilla roja](https://images.unsplash.com/photo-1542291026-7eec264c27ff) y [zapatilla blanca](https://images.unsplash.com/photo-1600269452121-4f2416e55c28).

## Reportes y permisos

El administrador edita el stock y ve todas las ventas. Los vendedores consultan el stock y gestionan sus propias ventas. El panel general y el filtro por empleado usan ventas con pago verificado. El día se registra al crear la venta en horario de Buenos Aires. Las ventas previas a la incorporación de cuentas quedan sin empleado ni fecha registrados.

## Vercel y Supabase

1. Ejecutá [supabase/cajaqr.sql](supabase/cajaqr.sql) en el editor SQL del proyecto Supabase compartido. Crea el esquema privado `cajaqr`, sus tablas y las categorías iniciales.
2. Configurá localmente `CAJA_DATABASE_URL` con la URL del **Session pooler** de Supabase con TLS. En el entorno del servidor usá una cuenta PostgreSQL dedicada con acceso de lectura y escritura al esquema `cajaqr`. Concedele `USAGE` en el esquema, `SELECT, INSERT, UPDATE` en las tablas y `USAGE` en las secuencias del esquema. Reservá las credenciales de propietario para instalar el esquema.
3. Con esa conexión configurada, ejecutá `.venv/bin/python -m flask --app app crear-usuarios` y `.venv/bin/python demo_catalog.py` desde esta carpeta. El primer comando genera contraseñas para las cuentas nuevas. Conviene guardar esas contraseñas antes de cerrar la terminal.
4. Importá el repositorio en Vercel como Flask. Configurá `CAJA_DATABASE_URL` y un valor aleatorio de al menos 32 bytes para `CAJA_SESSION_KEY` como variables privadas del entorno a desplegar. `CAJA_PUBLIC_URL` es opcional si se usa el dominio de producción del proyecto de Vercel. Para una prueba con QR desde el celular, la página del comprador tiene que ser accesible desde esa URL.
5. Después de desplegar, probá el login, una venta con QR, la subida de una imagen de prueba desde otro dispositivo y la entrega desde Caja.

La instalación remota arranca con sus propios usuarios, catálogo y ventas. Los datos de prueba guardados en el SQLite local quedan en esa computadora.

Para mostrar el alias receptor junto al importe en el QR, configurá `CAJA_TRANSFER_ALIAS` con el alias verificado del comercio. El botón intenta abrir la app de Mercado Pago. Si el dispositivo no admite el enlace, el comprador puede abrir la app manualmente y pegar los datos.

## Cobros por importe y pagos parciales

En Caja, **Cobro por importe** permite generar una venta sin productos. Se puede activar **Permitir pagos parciales** para cobros por importe y carritos. Cada comprador puede usar el mismo QR para cargar su parte. La lectura de imágenes se realiza en el navegador con Tesseract.js y propone un monto si identifica un único importe en pesos. El vendedor contrasta y confirma cada importe acreditado. Solo los importes verificados restan del saldo, y al cubrirlo la venta queda con el pago completo. El registro de entrega sigue siendo una acción independiente.

En PostgreSQL, aplicar primero la migración [de pagos parciales](supabase/partial-payments.sql). SQLite aplica los cambios al iniciar. Los comprobantes parciales siguen en la base de datos y solo están visibles para usuarios de Caja QR autorizados a ver la venta.

## Configuración inicial

Al entrar por primera vez a Caja con una cuenta de administrador, se abre **Configuración**. Desde ahí se puede definir el rubro, crear hasta 10 categorías con un ícono y cargar el inventario inicial. Después de guardar el rubro, Caja abre normalmente y la configuración queda disponible en el menú. En PostgreSQL, aplicar [la migración de configuración](supabase/store-setup.sql) antes de desplegar.

## Administración de comercios

Aplicá [la migración de comercios](supabase/stores.sql) en PostgreSQL después de las migraciones anteriores. En SQLite se aplica automáticamente. Las cuentas y los datos previos quedan en **Comercio inicial**.

Creá el usuario de plataforma con `.venv/bin/python -m flask --app app crear-admin-neda`. Al entrar como `neda`, el panel **Comercios** permite registrar establecimientos, crear el primer administrador, asignar un correo de Google y gestionar el estado de mantenimiento y el acceso. Guardar **Suspendido** bloquea las cuentas del comercio, incluso las que tenían sesión abierta, y deja indisponibles sus QR. El estado de pago se registra manualmente.

El administrador de cada comercio completa su configuración y crea vendedores desde **Equipo**. El correo registrado en el panel identifica la cuenta elegida para Drive. La autorización OAuth y la subida de archivos a Drive se implementarán por separado.
