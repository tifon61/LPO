# Cómo publicar la API de la Davis en tu propio servidor

Esto corre en la computadora "puente" (la que tiene salida a internet), no
en GitHub. La idea es simple: un script Python escribe un archivo
`davis-api.json` cada 5 minutos, y un servidor web cualquiera (nginx, apache,
o incluso `python3 -m http.server`) lo sirve como si fuera una API. No hay
ningún programa corriendo todo el tiempo — solo un archivo que se reescribe
solo.

## 1. Llevar el código al servidor

En la computadora puente, cloná (o actualizá) el repo:

```bash
git clone https://github.com/tifon61/LPO.git
cd LPO
pip3 install -r scripts/requirements.txt
```

## 2. Probarlo a mano una vez

```bash
python3 scripts/davis_api_actualizar.py
```

Si funciona, va a imprimir algo como:

```
OK: 288 registros de las últimas 24h. Último: 2026-12-20T18:10:00-03:00. Guardado en /ruta/al/repo/data/davis-api.json
```

y vas a tener el archivo en `data/davis-api.json`. Abrilo y fijate que tenga
sentido (`ultimo` con los datos más recientes, `historial_24h` con una
lista).

Si da error de certificado SSL, revisá que `scripts/extra_ca_certs.pem`
esté presente (ya viene en el repo, no hay que crearlo).

## 3. Automatizarlo con cron

Editá el crontab de tu usuario:

```bash
crontab -e
```

Y agregá una línea (ajustá la ruta a donde clonaste el repo):

```
*/5 * * * * /usr/bin/python3 /home/TU_USUARIO/LPO/scripts/davis_api_actualizar.py >> /var/log/davis-api.log 2>&1
```

Esto lo corre cada 5 minutos. Para revisar que esté andando:

```bash
tail -f /var/log/davis-api.log
```

(si `/var/log` no te deja escribir sin ser root, cambiá la ruta del log a
algo como `/home/TU_USUARIO/davis-api.log`).

## 4. Servirlo con nginx

Si ya tenés nginx instalado, lo más simple es un symlink desde la carpeta
que nginx sirve hacia el archivo que genera el script:

```bash
sudo mkdir -p /var/www/davis-api
sudo ln -s /home/TU_USUARIO/LPO/data/davis-api.json /var/www/davis-api/davis.json
```

Y un bloque de servidor mínimo (`/etc/nginx/sites-available/davis-api`):

```nginx
server {
    listen 80;
    server_name TU_DOMINIO_O_IP;

    location /davis.json {
        root /var/www/davis-api;
        add_header Access-Control-Allow-Origin *;  # para que una página web en otro dominio pueda leerlo
        add_header Cache-Control "no-cache";
    }
}
```

Activalo y recargá nginx:

```bash
sudo ln -s /etc/nginx/sites-available/davis-api /etc/nginx/sites-enabled/
sudo nginx -t   # chequea que la config esté bien escrita antes de aplicarla
sudo systemctl reload nginx
```

Listo: `http://TU_DOMINIO_O_IP/davis.json` ya es la "API". Cualquier
página web, script o app puede hacer un `fetch`/`GET` a esa URL y recibir
el JSON con el último dato y las últimas 24hs.

## 5. Si no tenés nginx todavía (prueba rápida)

Para probar sin instalar nada:

```bash
cd /home/TU_USUARIO/LPO/data
python3 -m http.server 8080
```

y entrás a `http://TU_IP:8080/davis-api.json`. Esto es solo para probar:
no lo dejes corriendo así en producción (no es tan robusto como nginx ante
reinicios, muchas conexiones, etc.), pero sirve para confirmar que el JSON
se puede leer desde otra máquina.

## 6. Publicarlo en internet con Tailscale Funnel (como quedó en el servidor tifon)

Si la máquina ya publica otra cosa por Funnel en la dirección principal (en el
servidor tifon, la copia pública de la plataforma meteo, puerto 8081), **no**
uses `tailscale funnel --bg 8088` a secas: reemplaza la dirección principal y
tapa lo que había. Publicalo en una ruta propia:

```bash
sudo tailscale funnel --bg --set-path /davis-api http://127.0.0.1:8088
tailscale funnel status     # tiene que mostrar "/" y "/davis-api" por separado
```

La URL queda `https://<maquina>.<red>.ts.net/davis-api/davis.json` (Funnel le
saca `/davis-api` antes de pasarle el pedido a nginx).

## Qué trae el JSON

- `estacion`: nombre, coordenadas, altura y altura del anemómetro (40 m).
- `unidades`: la unidad de cada campo de los registros (km/h, °C, hPa, mm...).
- `nota_tiempo`: el `timestamp` es el FIN del intervalo de 5 minutos, en hora
  argentina.
- `ultimo` y `historial_24h`: los registros.

## Notas

- La EMA Campo (la que lee este archivo) **no tiene anemómetro instalado**.
  Los campos `viento_vel`, `viento_dir`, `viento_vel_max` y `viento_dir_max`
  van a venir siempre en `0.0` / `null`. Eso es normal, no una falla del
  script ni de la estación.
- La EMA Torre sí mide viento, pero su anemómetro tiene algún problema
  pendiente de confirmar (sin precisar todavía qué falla exactamente) —
  si en el futuro se arma una API para esa estación, primero hay que
  averiguar el detalle antes de confiar en esos datos.
- El script sobreescribe el archivo de forma atómica (escribe en un
  `.tmp` y después lo renombra), así que nginx nunca va a servir un JSON a
  medio escribir, aunque el cron se superponga con una lectura.

## 7. Versión para el servidor web de la facultad (un solo archivo)

`scripts/davis_api_fcag.py` hace lo mismo que `davis_api_actualizar.py` pero
en **un solo archivo y sin dependencias** (solo Python 3): pensado para
correr en el servidor donde ya están los `downld08.txt`, leyéndolos del disco.
Es un archivo aparte a propósito: si falla, no rompe ningún otro script.

```bash
python3 davis_api_fcag.py --campo /ruta/davis/campo/downld08.txt \
    --torre /ruta/davis/torre/downld08.txt --salida /ruta/publica/davis/davis.json
```

Con cron cada 5 minutos, o llamándolo desde otro script de Python con
`davis_api_fcag.generar(campo, torre, salida)` (ver el encabezado del archivo).
