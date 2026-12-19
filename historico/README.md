# Archivo Histórico de Observaciones (standalone)

Programa aparte de `programa/` (el de carga diaria de LPO) — este lee los
Excel anuales con décadas de observaciones ya cargadas (uno por año) y los
junta en una base SQLite local, para poder ver/graficar cualquier período
y exportarlo a CSV. Además, puede traer (de solo lectura) lo que ya está
cargado en la misma Google Sheet que usan `programa/` y la web, así el
año en curso se va completando solo sin depender de un Excel a mano en
paralelo. Nunca escribe nada en la Sheet ni en los Excel — solo lee y
guarda en su propia base local (`historico.db`), en esta misma
computadora.

## Formato esperado de los Excel

Un archivo por año, con las columnas en este orden (ver `importador.py`
para el detalle exacto):

```
FECHA | AÑO | HORA | T. SECO | T. HUMEDO | T. MAX | T. MIN | PR | TV | HR |
T. ADJUNTO | BAROMETRO | P. N. ESTACION | P. N. MAR | P.N.M. hPa | LLUVIA |
HORA (repetida) | (vacía) | (fecha auxiliar) | Acum. Diario UTC
```

Se lee por **posición** de columna, no por el texto del título — en 50
años de archivos armados por distintas personas los títulos pueden variar
un poco (como un espacio de más), pero la posición se mantuvo. Si un
archivo en particular tiene el encabezado muy distinto, el programa avisa
igual pero intenta importarlo — conviene revisar ese archivo a mano si
aparece ese aviso.

Acepta tanto números ya numéricos como texto con coma decimal ("15,5"),
y trata "/" o cualquier texto no numérico como "sin dato" (no rompe la
importación, esa celda queda vacía).

## Cómo correrlo

```bash
cd historico
pip install -r requirements.txt
python3 main.py
```

La primera vez crea `historico.db` (vacío) en esta misma carpeta.

### Si la compu es de 32 bits (Windows "x86")

Mismo problema y misma solución que en `programa/` (ver
`programa/README.md`, sección "Si la compu es de 32 bits"): `matplotlib`
no trae paquetes precompilados para 32 bits en versiones recientes. Usá
Python 3.10 (32-bit) y estas versiones específicas:

```
py -3.10 -m pip install openpyxl xlrd Pillow numpy==1.21.6 matplotlib==3.5.3 kiwisolver==1.4.4 ttkbootstrap==2.2.3
```

## Empaquetarlo como .exe con instalador (Windows)

Mismo criterio que `programa/` (ver `programa/README.md` para la
explicación completa): hay que compilarlo en Windows, con Python 3.10 y
PyInstaller ya instalados (ver la sección de 32 bits arriba — ya deja
`pyinstaller` instalado también).

```
actualizar.bat
```

Doble clic después de bajar el código actualizado del repositorio (mismo
lugar de siempre: `historico\`). Regenera `dist\HistoricoLPO.exe` y
compila el instalador, y al final te dice dónde quedó
`Instalador_HistoricoLPO.exe` — correlo para instalar o actualizar. Queda
como una aplicación de Windows aparte, con su propio ícono (el logo en
azul) y su propio acceso directo — no reemplaza ni se mezcla con
"Observaciones LPO" (el programa de carga diaria).

## Uso

1. **Importar todo** — la primera vez (o si sumaste años viejos que
   todavía no estaban cargados), elegís la carpeta donde están todos los
   Excel y se importan todos juntos. Se recuerda esa carpeta para el paso
   siguiente.
2. **Actualizar año actual** — para el uso de todos los días: vuelve a
   leer *solo* el Excel de este año (lo encuentra buscando el año actual
   en el nombre del archivo, ej. "2026.xlsx" o "Datos_2026.xlsx") —mucho
   más rápido que reimportar los 50 años cada vez. Si todavía no se usó
   "Importar todo" una vez, pide la carpeta la primera vez y después ya
   la recuerda sola.
3. Reimportar un archivo (por cualquiera de los dos botones) nunca
   duplica: una observación con la misma fecha+hora que ya existía se
   actualiza en vez de agregarse de nuevo. Así que no pasa nada si se
   aprieta "Actualizar año actual" varias veces seguidas, o si se vuelve
   a hacer "Importar todo" sobre la misma carpeta.
4. **Actualizar desde la Sheet** — trae las observaciones que ya están
   cargadas en la misma Google Sheet que usan `programa/` y la web
   (necesita internet). Las descartadas no se traen. Igual que con los
   Excel, una observación que ya existía (misma fecha+hora) se actualiza
   en vez de duplicarse — se puede apretar las veces que haga falta.
5. **Ver / graficar un período** — elegís la variable y el rango de
   fechas (dd/mm/aaaa), apretás "Graficar" y se dibuja la serie + se
   llena la tabla de abajo (si el período es muy largo, la tabla solo
   muestra las primeras 2000 filas, pero el gráfico y el CSV sí usan
   todo el período).
6. **Exportar período a CSV** — exporta exactamente lo que se graficó la
   última vez. Antes de exportar, deja elegir con un tilde qué variables
   incluir (Fecha y Hora van siempre); recuerda la elección para la
   próxima vez. Usa BOM UTF-8 y la directiva `sep=,` para que Excel en
   configuración regional argentina no mezcle todo en una sola columna.
7. **Extremos** — para una variable y un período, el valor más alto y más
   bajo registrado con su fecha y hora exactas, más el ranking de los 10
   más extremos en cada sentido.
8. **Climatología mensual** — para cada mes del año (independiente del
   año calendario), el promedio histórico a lo largo de todos los años
   cargados, con gráfico, más el año en que ese mes tuvo el valor más alto
   y el más bajo. Para la lluvia, en vez de promedio muestra el total
   acumulado típico de ese mes (tiene más sentido que promediar lecturas
   sueltas).
9. **Climatología estacional** — lo mismo que la mensual pero agrupado de
   a 3 meses (Verano/Otoño/Invierno/Primavera, hemisferio sur). El verano
   incluye diciembre del año anterior (ej. "Verano 1991" = dic 1990 + ene
   y feb 1991).
10. **Informe de una estación** — compara una estación del año puntual
    (ej. "Invierno 2025") contra el promedio histórico de esa misma
    estación, variable por variable, para ver rápido si vino más cálido/
    frío/lluvioso que lo normal.

## Estructura

- `main.py` — interfaz (ttkbootstrap/Tkinter): importar, graficar, tabla, exportar CSV, extremos, climatología e informes.
- `importador.py` — lectura de los Excel anuales (.xlsx y .xls) y conversión a filas listas para la base.
- `sync_sheet.py` — trae (de solo lectura) las observaciones ya cargadas en la Google Sheet de `programa/`.
- `db.py` — almacenamiento local en SQLite, incluidas las consultas de extremos y climatología.
- `config.py` — recuerda la carpeta de los Excel (para "Actualizar año actual") y las columnas elegidas para exportar a CSV.
- `rutas.py` — resuelve dónde guardar la base y dónde están los recursos (ícono, logo), tanto corriendo `python main.py` como empaquetado en un `.exe`.
- `img/logo-historico.png`, `icono.ico` — el logo de la estación, recoloreado en azul (el del programa de carga diaria es dorado), para distinguir de un vistazo qué ventana es cada una cuando están las dos abiertas.
